# job_search/scoring/engine.py
"""
Scoring engine: takes a JobOffer (with raw fields filled by an adapter)
and returns the same offer with match_score, matched_lane, match_reasons,
and rejection_flags populated.
"""

import re

from job_search.discovery.schema import JobOffer
from job_search.discovery import config


# Backend-positive tech keywords used to guard title-based rejections
_BACKEND_SIGNALS = {"php", "laravel", "backend", "fullstack", "api", "rest api"}


def _word_match(keyword: str, text: str) -> bool:
    """Return True if keyword appears as a whole word (or phrase) in text."""
    pattern = r"(?<![a-z0-9])" + re.escape(keyword) + r"(?![a-z0-9])"
    return bool(re.search(pattern, text))


def _score_technologies(offer: JobOffer) -> tuple[int, list[str]]:
    tech_lower = {t.lower() for t in offer.technologies}
    title_lower = offer.title.lower()

    points = 0
    reasons: list[str] = []
    for keyword, pts in config.TECH_POSITIVE:
        # Exact set membership for technologies, word-boundary match for title
        if keyword in tech_lower or _word_match(keyword, title_lower):
            points += pts
            reasons.append(f"tech:{keyword}(+{pts})")
    return points, reasons


def _score_title(offer: JobOffer) -> tuple[int, list[str]]:
    title_lower = offer.title.lower()
    points = 0
    reasons: list[str] = []
    for phrase, pts in config.TITLE_POSITIVE:
        if phrase in title_lower:
            points += pts
            reasons.append(f"title:{phrase}(+{pts})")
            break  # only best match
    return points, reasons


def _score_location(offer: JobOffer) -> tuple[int, list[str]]:
    mode = (offer.remote_mode or "").lower()
    location = (offer.location or "").lower()

    if "remote" in mode or "remote" in location:
        pts = config.LOCATION_SCORES["remote"]
        return pts, [f"location:remote(+{pts})"]

    if "hybrid" in mode:
        if config.HOME_CITY in location:
            pts = config.LOCATION_SCORES["hybrid_poznan"]
            return pts, [f"location:hybrid-poznan(+{pts})"]
        pts = config.LOCATION_SCORES["office_other"]
        return pts, [f"location:hybrid-other({pts})"]

    # office / stationary
    if config.HOME_CITY in location:
        pts = config.LOCATION_SCORES["office_poznan"]
        return pts, [f"location:office-poznan(+{pts})"]

    pts = config.LOCATION_SCORES["office_other"]
    return pts, [f"location:office-other({pts})"]


def _score_salary(offer: JobOffer) -> tuple[int, list[str]]:
    sal = offer.salary_min
    if sal is None:
        return config.SALARY_SCORES["unknown"], ["salary:unknown"]

    unit = (offer.salary_unit or "month").lower()

    if unit == "hour":
        # Hourly scoring against PLN/h thresholds
        if sal >= config.SALARY_HOURLY_GOOD_MIN:
            pts = config.SALARY_SCORES["good"]
            return pts, [f"salary:hourly-good(+{pts})"]
        if sal >= config.SALARY_HOURLY_TARGET_MIN:
            pts = config.SALARY_SCORES["target"]
            return pts, [f"salary:hourly-target(+{pts})"]
        if sal >= config.SALARY_HOURLY_BRIDGE_MIN:
            pts = config.SALARY_SCORES["bridge"]
            return pts, [f"salary:hourly-bridge(+{pts})"]
        if sal >= config.SALARY_HOURLY_RESCUE_MIN:
            pts = config.SALARY_SCORES["rescue"]
            return pts, [f"salary:hourly-rescue({pts})"]
        pts = config.SALARY_SCORES["below"]
        return pts, [f"salary:hourly-below-rescue({pts})"]

    # Monthly scoring
    if sal >= config.SALARY_GOOD_MIN:
        pts = config.SALARY_SCORES["good"]
        return pts, [f"salary:good(+{pts})"]
    if sal >= config.SALARY_TARGET_MIN:
        pts = config.SALARY_SCORES["target"]
        return pts, [f"salary:target(+{pts})"]
    if sal >= config.SALARY_BRIDGE_MIN:
        pts = config.SALARY_SCORES["bridge"]
        return pts, [f"salary:bridge(+{pts})"]
    if sal >= config.SALARY_RESCUE_MIN:
        pts = config.SALARY_SCORES["rescue"]
        return pts, [f"salary:rescue({pts})"]
    pts = config.SALARY_SCORES["below"]
    return pts, [f"salary:below-rescue({pts})"]


def _score_seniority(offer: JobOffer) -> tuple[int, list[str]]:
    level = (offer.seniority or "unknown").lower()
    if level not in config.SENIORITY_SCORES:
        level = "unknown"
    pts = config.SENIORITY_SCORES[level]
    label = f"seniority:{level}({'+' if pts >= 0 else ''}{pts})"
    return pts, [label]


def _check_rejections(offer: JobOffer) -> list[str]:
    flags: list[str] = []
    combined = offer.title.lower() + " " + " ".join(offer.technologies).lower()
    for keyword, label in config.REJECT_SIGNALS:
        if keyword in combined:
            flags.append(label)
    return flags


def _is_php_cms_only(offer: JobOffer) -> bool:
    """Hard reject PHP offers that are CMS-only (WordPress, Magento, Drupal…) without Laravel/Symfony."""
    combined = offer.title.lower() + " " + " ".join(offer.technologies).lower()
    has_cms = any(signal in combined for signal in config.PHP_CMS_SIGNALS)
    if not has_cms:
        return False
    has_quality = any(signal in combined for signal in config.PHP_QUALITY_SIGNALS)
    return not has_quality


def _is_principal_role(offer: JobOffer) -> bool:
    """Hard reject Principal/Staff/Distinguished roles — beyond current seniority level."""
    title_lower = offer.title.lower()
    seniority_lower = (offer.seniority or "").lower()
    if seniority_lower == "principal":
        return True
    return any(sig in title_lower for sig in config.PRINCIPAL_SENIORITY_SIGNALS)


def _is_golang_primary(offer: JobOffer) -> bool:
    """Hard reject offers where Go/Golang is the primary stack with no PHP/Laravel/Symfony.

    A Golang title (e.g. 'Senior Backend Engineer (Golang)') or Golang as the only
    backend tech is useless without Go skills. Exception: polyglot roles that also
    list PHP/Laravel/Symfony are allowed through.
    """
    title_lower = offer.title.lower()
    tech_lower = {t.lower() for t in offer.technologies}

    golang_in_title = any(sig in title_lower for sig in config.GOLANG_TITLE_SIGNALS)
    golang_in_tech = any(sig in tech_lower for sig in config.GOLANG_TECH_SIGNALS)

    if not golang_in_title and not golang_in_tech:
        return False

    # Allow through if any rescue signal (PHP/Laravel/Symfony) is present
    has_rescue = any(sig in tech_lower for sig in config.GOLANG_RESCUE_SIGNALS)
    return not has_rescue


def _is_hard_reject(offer: JobOffer, rejection_flags: list[str]) -> bool:
    """Title-based hard reject: frontend title with no backend signal, or PHP CMS-only."""
    title_lower = offer.title.lower()
    tech_lower = {t.lower() for t in offer.technologies}

    for fragment in config.TITLE_REJECT_FRAGMENTS:
        if fragment in title_lower:
            # Only reject if there's no backend signal in tech list
            if not tech_lower.intersection(_BACKEND_SIGNALS):
                return True

    if _is_php_cms_only(offer):
        return True

    if _is_principal_role(offer):
        return True

    if _is_golang_primary(offer):
        return True

    return False


def _derive_fit_flags(offer: JobOffer) -> dict[str, bool]:
    """Derive primary/secondary stack and backend ownership flags from offer data."""
    combined_lower = offer.title.lower() + " " + " ".join(offer.technologies).lower()
    tech_lower = {t.lower() for t in offer.technologies}

    has_primary = any(
        sig in tech_lower or _word_match(sig, offer.title.lower())
        for sig in config.PRIMARY_STACK_SIGNALS
    )
    has_secondary = any(
        sig in tech_lower or sig in combined_lower
        for sig in config.SECONDARY_BACKEND_STACK_SIGNALS
    )
    has_backend_ownership = any(
        sig in tech_lower or _word_match(sig, combined_lower)
        for sig in config.BACKEND_OWNERSHIP_SIGNALS
    )
    return {
        "has_primary": has_primary,
        "has_secondary": has_secondary,
        "has_backend_ownership": has_backend_ownership,
    }


def _classify_lane(score: int, is_hard_reject: bool, fit: dict[str, bool]) -> str:
    if is_hard_reject:
        return "Reject"

    # Lane cap for secondary-only stack (Node.js/Python without PHP/Laravel/Symfony)
    if not fit["has_primary"] and fit["has_secondary"]:
        # Secondary-only roles use a lower Reject threshold (30 vs 40)
        # so a solid Node.js/Python offer still surfaces as C-selective
        if score < config.SCORE_BAND_C - 10:
            return "Reject"
        if not fit["has_backend_ownership"]:
            # Secondary stack + no backend ownership → C-selective
            return "C-selective"
        # Secondary stack + backend ownership → B-expand at best (never A-core)
        if score >= config.SCORE_BAND_B:
            return "B-expand"
        return "C-selective"

    # Primary stack (PHP/Laravel/Symfony) — full lane range
    if score < config.SCORE_BAND_C:
        return "Reject"
    if score >= config.SCORE_BAND_A:
        return "A-core"
    if score >= config.SCORE_BAND_B:
        return "B-expand"
    return "C-selective"


def _score_mid_php_bridge(
    offer: JobOffer, fit: dict[str, bool]
) -> tuple[int, list[str]]:
    """
    Bonus for mid-level PHP/Laravel/Symfony offers with adequate salary.

    A mid PHP developer asking 16k+ PLN/month is a legitimate hire target.
    Without this bonus these offers land at C-selective (59); the bonus pushes
    them into B-expand so they surface for review.
    """
    if (offer.seniority or "").lower() != "mid":
        return 0, []
    if not fit["has_primary"]:
        return 0, []
    sal = offer.salary_min
    if sal is None:
        return 0, []
    unit = (offer.salary_unit or "month").lower()
    if unit != "month":
        return 0, []
    if sal >= config.MID_PHP_MIN_SALARY:
        pts = config.MID_PHP_BRIDGE_BONUS
        return pts, [f"mid-php-bridge-salary(+{pts})"]
    return 0, []


def _score_symfony_php_combo(offer: JobOffer) -> tuple[int, list[str]]:
    """
    Small bonus when both 'symfony' and 'php' appear explicitly in technologies.

    A Symfony-only senior caps at B-expand by design (reduced weight).
    But when the candidate also lists plain PHP, it signals a proper PHP backend
    developer — not a framework specialist — and the offer should be able to
    clear the A-core threshold on an otherwise strong profile.
    """
    tech_lower = {t.lower() for t in offer.technologies}
    if "symfony" in tech_lower and "php" in tech_lower:
        pts = config.SYMFONY_PHP_COMBO_BONUS
        return pts, [f"tech:symfony-php-combo(+{pts})"]
    return 0, []


def score_offer(offer: JobOffer) -> JobOffer:
    """Score and classify a JobOffer. Returns updated offer (mutated in place)."""
    reasons: list[str] = []
    total = 0

    pts, r = _score_technologies(offer)
    total += pts
    reasons.extend(r)

    pts, r = _score_title(offer)
    total += pts
    reasons.extend(r)

    pts, r = _score_location(offer)
    total += pts
    reasons.extend(r)

    pts, r = _score_salary(offer)
    total += pts
    reasons.extend(r)

    pts, r = _score_seniority(offer)
    total += pts
    reasons.extend(r)

    rejection_flags = _check_rejections(offer)
    hard_reject = _is_hard_reject(offer, rejection_flags)
    fit = _derive_fit_flags(offer)

    pts, r = _score_mid_php_bridge(offer, fit)
    total += pts
    reasons.extend(r)

    pts, r = _score_symfony_php_combo(offer)
    total += pts
    reasons.extend(r)

    offer.match_score = total
    offer.match_reasons = reasons
    offer.rejection_flags = rejection_flags
    offer.matched_lane = _classify_lane(total, hard_reject, fit)
    return offer
