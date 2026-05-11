# job_search/discovery/deduplication.py
"""
Cross-source deduplication of job offers.

Two offers are considered duplicates when either:
  1. (normalized_company, normalized_title) match — same role, different source
  2. (normalized_company, salary_min, salary_max) match — same comp band, possibly
     slightly different title wording; only applied when salary is known on both

When duplicates are found the offer from the highest-priority source is kept.
Source priority (lower index = preferred):
  justjoin > nofluffjobs > pracuj > solidjobs > eldorado
"""

import re
import logging
from job_search.discovery.schema import JobOffer

logger = logging.getLogger("discovery")

# Preferred source order — lower index wins when deduplicating
SOURCE_PRIORITY: list[str] = [
    "justjoin",
    "nofluffjobs",
    "pracuj",
    "solidjobs",
    "eldorado",
]


def _source_rank(source: str) -> int:
    """Lower rank = higher priority. Unknown sources go last."""
    try:
        return SOURCE_PRIORITY.index(source.lower())
    except ValueError:
        return len(SOURCE_PRIORITY)


def _norm_company(name: str) -> str:
    """Lowercase, strip punctuation, collapse whitespace."""
    s = name.lower()
    s = re.sub(r"[^\w\s]", "", s)  # remove punctuation
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _norm_title(title: str) -> str:
    """Lowercase, strip punctuation, collapse whitespace."""
    s = title.lower()
    s = re.sub(r"[^\w\s]", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def deduplicate(offers: list[JobOffer]) -> list[JobOffer]:
    """
    Remove duplicate offers, keeping the highest-priority source version.

    Returns a new list — input is not mutated.
    """
    # Maps fingerprint → index of currently kept offer in `kept` list
    by_title: dict[tuple, int] = {}  # (norm_company, norm_title) → kept_idx
    by_salary: dict[tuple, int] = {}  # (norm_company, sal_min, sal_max) → kept_idx

    kept: list[JobOffer] = []
    dropped = 0

    for offer in offers:
        nc = _norm_company(offer.company)
        nt = _norm_title(offer.title)
        title_key = (nc, nt)

        # Build salary key only when both bounds are known
        salary_key = None
        if offer.salary_min is not None and offer.salary_max is not None:
            salary_key = (nc, offer.salary_min, offer.salary_max)

        # Check for existing duplicate
        existing_idx: int | None = None
        if title_key in by_title:
            existing_idx = by_title[title_key]
        elif salary_key and salary_key in by_salary:
            existing_idx = by_salary[salary_key]

        if existing_idx is not None:
            existing = kept[existing_idx]
            if _source_rank(offer.source) < _source_rank(existing.source):
                # New offer comes from a better source — replace
                logger.debug(
                    "Dedup: replacing [%s] %r with [%s] (better source)",
                    existing.source,
                    offer.title,
                    offer.source,
                )
                kept[existing_idx] = offer
                # Update fingerprint maps to point to same index (value unchanged)
                by_title[title_key] = existing_idx
                if salary_key:
                    by_salary[salary_key] = existing_idx
            else:
                logger.debug(
                    "Dedup: dropping [%s] %r (kept [%s])",
                    offer.source,
                    offer.title,
                    existing.source,
                )
            dropped += 1
            continue

        # No duplicate found — add to kept
        idx = len(kept)
        kept.append(offer)
        by_title[title_key] = idx
        if salary_key:
            by_salary[salary_key] = idx

    logger.info(
        "Deduplication: %d → %d offers (%d duplicates removed)",
        len(offers),
        len(kept),
        dropped,
    )
    return kept
