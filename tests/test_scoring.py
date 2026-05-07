# job_search/tests/test_scoring.py
import pytest
from job_search.discovery.schema import JobOffer
from job_search.scoring.engine import score_offer
from job_search.discovery.adapters._salary import parse_salary


def _make_offer(**kwargs) -> JobOffer:
    defaults = dict(
        source="justjoin",
        scraped_at="2026-05-05T10:00:00",
        company="TestCo",
        title="Senior PHP Developer",
        url="https://example.com/1",
        location="Remote",
        remote_mode="remote",
        employment_type="b2b",
        salary_raw="22 000 PLN",
        salary_min=22000,
        salary_max=26000,
        salary_unit="month",
        seniority="senior",
        technologies=["php", "laravel", "mysql"],
        matched_lane="",
        match_score=0,
        match_reasons=[],
        rejection_flags=[],
        is_seen_before=False,
    )
    defaults.update(kwargs)
    return JobOffer(**defaults)


def test_strong_php_senior_remote_is_a_core():
    offer = _make_offer()
    result = score_offer(offer)
    assert result.matched_lane == "A-core"
    assert result.match_score >= 80


def test_frontend_developer_title_is_rejected():
    offer = _make_offer(title="Frontend Developer", technologies=["react", "css"])
    result = score_offer(offer)
    assert result.matched_lane == "Reject"


def test_junior_role_has_negative_seniority_score():
    """Junior role should be scored lower than senior — may or may not be Reject."""
    senior_offer = _make_offer(seniority="senior")
    junior_offer = _make_offer(seniority="junior")
    senior_result = score_offer(senior_offer)
    junior_result = score_offer(junior_offer)
    assert junior_result.match_score < senior_result.match_score


def test_office_outside_poznan_scores_lower_than_remote():
    remote_offer = _make_offer(remote_mode="remote", location="Remote")
    office_offer = _make_offer(remote_mode="office", location="Warszawa")
    remote_result = score_offer(remote_offer)
    office_result = score_offer(office_offer)
    assert office_result.match_score < remote_result.match_score


def test_no_salary_does_not_crash():
    offer = _make_offer(salary_min=None, salary_max=None, salary_raw="")
    result = score_offer(offer)
    assert isinstance(result.match_score, int)


def test_match_reasons_populated():
    offer = _make_offer()
    result = score_offer(offer)
    assert len(result.match_reasons) > 0


def test_below_rescue_salary_has_heavy_penalty():
    offer = _make_offer(salary_min=8000, salary_max=10000)
    result = score_offer(offer)
    rescue_offer = _make_offer(salary_min=22000, salary_max=26000)
    rescue_result = score_offer(rescue_offer)
    assert result.match_score < rescue_result.match_score


def test_lane_b_for_mid_php_no_salary():
    offer = _make_offer(
        title="PHP Developer",
        seniority="mid",
        salary_min=None,
        salary_max=None,
        salary_raw="",
        technologies=["php", "laravel"],
    )
    result = score_offer(offer)
    assert result.matched_lane in ("A-core", "B-expand", "C-selective")


# --- Salary unit detection ---


def test_hourly_salary_parsed_as_hour():
    lo, hi, unit = parse_salary("130–140 PLN/h")
    assert unit == "hour"
    assert lo == 130
    assert hi == 140


def test_hourly_salary_godz_parsed_as_hour():
    lo, hi, unit = parse_salary("130–140 zł netto (+ VAT) / godz.")
    assert unit == "hour"
    assert lo == 130
    assert hi == 140


def test_monthly_salary_parsed_as_month():
    lo, hi, unit = parse_salary("22 000 – 26 000 PLN")
    assert unit == "month"
    assert lo == 22000
    assert hi == 26000


def test_unknown_salary_no_crash():
    lo, hi, unit = parse_salary("Undisclosed")
    assert lo is None
    assert hi is None
    assert unit == ""


# --- Hourly salary scoring ---


def test_hourly_good_salary_scored_correctly():
    """145+ PLN/h should score as 'good', not wrongly compared to monthly thresholds."""
    offer = _make_offer(
        salary_min=145, salary_max=160, salary_unit="hour", salary_raw="145–160 PLN/h"
    )
    result = score_offer(offer)
    assert any("hourly-good" in r for r in result.match_reasons)


def test_hourly_target_salary_scored_correctly():
    offer = _make_offer(
        salary_min=130, salary_max=140, salary_unit="hour", salary_raw="130–140 PLN/h"
    )
    result = score_offer(offer)
    assert any("hourly-target" in r for r in result.match_reasons)


def test_hourly_offer_not_scored_as_below_rescue():
    """130 PLN/h must NOT be scored as below-rescue (which monthly 130 PLN would be)."""
    offer = _make_offer(
        salary_min=130, salary_max=140, salary_unit="hour", salary_raw="130–140 PLN/h"
    )
    result = score_offer(offer)
    assert not any("below-rescue" in r for r in result.match_reasons)


# --- Stack lane rules ---


def test_symfony_backend_can_reach_a_core():
    offer = _make_offer(
        title="Senior Symfony Developer",
        technologies=["symfony", "php", "postgresql", "docker"],
    )
    result = score_offer(offer)
    assert result.matched_lane == "A-core"


def test_nodejs_role_capped_at_b_expand_with_backend_ownership():
    offer = _make_offer(
        title="Senior Backend Developer",
        technologies=["node.js", "postgresql", "docker", "api", "microservices"],
        salary_min=22000,
        salary_max=26000,
    )
    result = score_offer(offer)
    # Node.js without primary stack signals → max B-expand even with high score
    assert result.matched_lane in ("B-expand", "C-selective")
    assert result.matched_lane != "A-core"


def test_nodejs_role_without_backend_ownership_is_c_selective():
    offer = _make_offer(
        title="Node.js Developer",
        technologies=["node.js", "react", "typescript"],
        salary_min=22000,
        salary_max=26000,
    )
    result = score_offer(offer)
    assert result.matched_lane == "C-selective"


def test_python_role_without_backend_ownership_is_c_selective():
    offer = _make_offer(
        title="Senior Python Developer",
        technologies=["python", "django", "javascript"],
        salary_min=22000,
        salary_max=26000,
    )
    result = score_offer(offer)
    assert result.matched_lane == "C-selective"


def test_php_laravel_senior_remote_target_salary_is_a_core():
    """Canonical A-core: PHP+Laravel, senior, remote, target salary."""
    offer = _make_offer(
        title="Senior Laravel Developer",
        technologies=["php", "laravel", "mysql", "redis"],
        seniority="senior",
        remote_mode="remote",
        salary_min=22000,
        salary_max=26000,
        salary_unit="month",
    )
    result = score_offer(offer)
    assert result.matched_lane == "A-core"
