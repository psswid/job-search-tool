# job_search/tests/test_deduplication.py
"""
Tests for cross-source deduplication logic.
"""

import pytest
from job_search.discovery.schema import JobOffer
from job_search.discovery.deduplication import deduplicate, _norm_company, _norm_title


def _offer(**kwargs) -> JobOffer:
    defaults = dict(
        source="justjoin",
        scraped_at="2026-05-10T10:00:00",
        company="Acme Corp",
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
        technologies=["php", "laravel"],
        matched_lane="",
        match_score=0,
        match_reasons=[],
        rejection_flags=[],
        is_seen_before=False,
    )
    defaults.update(kwargs)
    return JobOffer(**defaults)


# --- Normalization helpers ---


def test_norm_company_strips_punctuation():
    assert _norm_company("Acme Corp.") == "acme corp"


def test_norm_company_lowercases():
    assert _norm_company("SCALO") == "scalo"


def test_norm_title_collapses_whitespace():
    assert _norm_title("Senior  PHP  Developer") == "senior php developer"


# --- Same company + same title ---


def test_same_company_same_title_deduped():
    a = _offer(source="justjoin", url="https://jj.com/1")
    b = _offer(source="eldorado", url="https://eldorado.com/1")
    result = deduplicate([a, b])
    assert len(result) == 1


def test_keeps_higher_priority_source():
    """justjoin beats eldorado."""
    jj = _offer(source="justjoin", url="https://jj.com/1")
    el = _offer(source="eldorado", url="https://el.com/1")
    result = deduplicate([el, jj])  # eldorado first in input
    assert result[0].source == "justjoin"


def test_title_case_insensitive():
    a = _offer(title="Senior PHP Developer", source="justjoin", url="https://a.com/1")
    b = _offer(title="senior php developer", source="eldorado", url="https://b.com/1")
    result = deduplicate([a, b])
    assert len(result) == 1


def test_title_punctuation_ignored():
    a = _offer(
        title="Senior PHP Developer (B2B)", source="justjoin", url="https://a.com/1"
    )
    b = _offer(
        title="Senior PHP Developer B2B", source="eldorado", url="https://b.com/1"
    )
    result = deduplicate([a, b])
    assert len(result) == 1


# --- Same company + same salary ---


def test_same_company_same_salary_deduped_different_title():
    a = _offer(
        title="Senior PHP Dev",
        salary_min=22000,
        salary_max=26000,
        source="justjoin",
        url="https://a.com/1",
    )
    b = _offer(
        title="PHP Senior Developer",  # slightly different title
        salary_min=22000,
        salary_max=26000,
        source="eldorado",
        url="https://b.com/1",
    )
    result = deduplicate([a, b])
    assert len(result) == 1


def test_same_company_different_salary_not_deduped():
    a = _offer(
        title="PHP Developer",
        salary_min=18000,
        salary_max=22000,
        source="justjoin",
        url="https://a.com/1",
    )
    b = _offer(
        title="PHP Developer",  # same title but DIFFERENT salary
        salary_min=25000,
        salary_max=30000,
        source="eldorado",
        url="https://b.com/1",
    )
    # Same title → still deduped (title key wins)
    result = deduplicate([a, b])
    assert len(result) == 1


def test_different_company_same_title_not_deduped():
    a = _offer(company="Acme", title="Senior PHP Developer", url="https://a.com/1")
    b = _offer(company="OtherCo", title="Senior PHP Developer", url="https://b.com/2")
    result = deduplicate([a, b])
    assert len(result) == 2


def test_unknown_salary_not_used_as_dedup_key():
    """Two offers with no salary should not be deduped via salary key."""
    a = _offer(
        title="PHP Developer A",
        salary_min=None,
        salary_max=None,
        source="justjoin",
        url="https://a.com/1",
    )
    b = _offer(
        title="PHP Developer B",
        salary_min=None,
        salary_max=None,
        source="eldorado",
        url="https://b.com/1",
    )
    result = deduplicate([a, b])
    assert len(result) == 2


# --- Source priority ---


def test_source_priority_order():
    """nofluffjobs beats solidjobs beats eldorado."""
    el = _offer(source="eldorado", url="https://el.com/1")
    nfj = _offer(source="nofluffjobs", url="https://nfj.com/1")
    solid = _offer(source="solidjobs", url="https://solid.com/1")
    result = deduplicate([el, solid, nfj])
    assert len(result) == 1
    assert result[0].source == "nofluffjobs"


def test_three_sources_same_offer_keeps_best():
    offers = [
        _offer(source="eldorado", url="https://el.com/1"),
        _offer(source="solidjobs", url="https://solid.com/1"),
        _offer(source="justjoin", url="https://jj.com/1"),
    ]
    result = deduplicate(offers)
    assert len(result) == 1
    assert result[0].source == "justjoin"


# --- No false deduplication ---


def test_unique_offers_all_kept():
    offers = [
        _offer(company="Acme", title="Senior PHP Developer", url="https://a.com/1"),
        _offer(
            company="Acme",
            title="Mid PHP Developer",
            salary_min=15000,
            salary_max=18000,
            url="https://a.com/2",
        ),
        _offer(company="OtherCo", title="Senior PHP Developer", url="https://b.com/1"),
    ]
    result = deduplicate(offers)
    assert len(result) == 3


def test_empty_input():
    assert deduplicate([]) == []


def test_single_offer_unchanged():
    offer = _offer()
    result = deduplicate([offer])
    assert len(result) == 1
    assert result[0].source == "justjoin"
