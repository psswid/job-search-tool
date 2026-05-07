# job_search/tests/test_schema.py
from dataclasses import fields
from job_search.discovery.schema import JobOffer


def test_joboffer_has_all_required_fields():
    field_names = {f.name for f in fields(JobOffer)}
    required = {
        "source",
        "scraped_at",
        "company",
        "title",
        "url",
        "location",
        "remote_mode",
        "employment_type",
        "salary_raw",
        "salary_min",
        "salary_max",
        "salary_unit",
        "seniority",
        "technologies",
        "matched_lane",
        "match_score",
        "match_reasons",
        "rejection_flags",
        "is_seen_before",
    }
    assert required.issubset(field_names), f"Missing fields: {required - field_names}"


def test_joboffer_can_be_instantiated_with_defaults():
    offer = JobOffer(
        source="test",
        scraped_at="2026-01-01T00:00:00",
        company="ACME",
        title="Senior PHP Developer",
        url="https://example.com",
        location="Remote",
        remote_mode="remote",
        employment_type="b2b",
        salary_raw="20 000 PLN",
        salary_min=20000,
        salary_max=25000,
        salary_unit="month",
        seniority="senior",
        technologies=["php", "laravel"],
        matched_lane="",
        match_score=0,
        match_reasons=[],
        rejection_flags=[],
        is_seen_before=False,
    )
    assert offer.source == "test"
    assert offer.salary_min == 20000
    assert offer.technologies == ["php", "laravel"]


def test_joboffer_optional_salary_fields_accept_none():
    offer = JobOffer(
        source="test",
        scraped_at="2026-01-01T00:00:00",
        company="ACME",
        title="PHP Developer",
        url="https://example.com/2",
        location="Poznań",
        remote_mode="office",
        employment_type="uop",
        salary_raw="",
        salary_min=None,
        salary_max=None,
        salary_unit="",
        seniority="unknown",
        technologies=[],
        matched_lane="",
        match_score=0,
        match_reasons=[],
        rejection_flags=[],
        is_seen_before=False,
    )
    assert offer.salary_min is None
    assert offer.salary_max is None
