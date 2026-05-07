"""Tests for the JustJoin RSC payload parser."""

import json
import re
import pytest

from job_search.discovery.adapters.justjoin import JustJoinAdapter


def _make_rsc_chunk(offers: list[dict]) -> str:
    """Encode a list of offer dicts as a __next_f RSC chunk string.

    JustJoin embeds RSC data as a JSON array (each element starts with
    {"applyUrl":...}) inside a JSON-escaped string.  The adapter extracts the
    chunk and does json.loads(f'"{chunk}"') to recover the RSC text, so we must
    produce exactly that encoding here.
    """
    # Use compact separators to match JustJoin's RSC format (no spaces after : or ,)
    rsc_text = json.dumps(offers, ensure_ascii=False, separators=(",", ":"))
    # JSON-encode the RSC text → what sits between the outer quotes in __next_f.push([1,"..."])
    return json.dumps(rsc_text, ensure_ascii=False)[1:-1]  # strip outer quotes


def _wrap_in_script(chunk: str) -> str:
    return f'<html><head></head><body><script>self.__next_f.push([1,"{chunk}"])</script></body></html>'


SAMPLE_OFFER = {
    "applyUrl": None,
    "slug": "codewave-senior-php-developer-wroclaw-php",
    "title": "Senior PHP Developer",
    "companyName": "Codewave",
    "workplaceType": "remote",
    "city": "Wrocław",
    "experienceLevel": "senior",
    "employmentTypes": [
        {
            "from": 20000,
            "to": 27000,
            "type": "b2b",
            "unit": "month",
            "currency": "PLN",
            "currencySource": "original",
        }
    ],
    "requiredSkills": ["PHP 8", "Laravel", "Docker", "MySQL"],
    "multilocation": [],
}

SAMPLE_OFFER_2 = {
    "applyUrl": None,
    "slug": "acme-mid-laravel-dev-warszawa",
    "title": "Mid Laravel Developer",
    "companyName": "Acme Corp",
    "workplaceType": "hybrid",
    "city": "Warszawa",
    "experienceLevel": "mid",
    "employmentTypes": [
        {
            "from": 12000,
            "to": 16000,
            "type": "b2b",
            "unit": "month",
            "currency": "PLN",
            "currencySource": "original",
        }
    ],
    "requiredSkills": ["Laravel", "Vue.js", "PostgreSQL"],
    "multilocation": [],
}


class TestJustJoinRSCParser:
    def setup_method(self):
        self.adapter = JustJoinAdapter()

    def _parse(self, offers: list[dict]) -> list:
        chunk = _make_rsc_chunk(offers)
        html = _wrap_in_script(chunk)
        return self.adapter._parse_html(html)

    def test_extracts_slug_and_url(self):
        results = self._parse([SAMPLE_OFFER])
        assert len(results) == 1
        assert (
            results[0].url
            == "https://justjoin.it/job-offer/codewave-senior-php-developer-wroclaw-php"
        )

    def test_extracts_title_and_company(self):
        results = self._parse([SAMPLE_OFFER])
        assert results[0].title == "Senior PHP Developer"
        assert results[0].company == "Codewave"

    def test_extracts_salary(self):
        results = self._parse([SAMPLE_OFFER])
        o = results[0]
        assert o.salary_min == 20000.0
        assert o.salary_max == 27000.0
        assert o.salary_unit == "month"
        assert "20000" in o.salary_raw
        assert "27000" in o.salary_raw

    def test_extracts_employment_type_b2b(self):
        results = self._parse([SAMPLE_OFFER])
        assert results[0].employment_type == "b2b"

    def test_extracts_remote_mode_remote(self):
        results = self._parse([SAMPLE_OFFER])
        assert results[0].remote_mode == "remote"

    def test_extracts_remote_mode_hybrid(self):
        results = self._parse([SAMPLE_OFFER_2])
        assert results[0].remote_mode == "hybrid"

    def test_hybrid_location_includes_city(self):
        results = self._parse([SAMPLE_OFFER_2])
        loc = results[0].location
        assert "Warszawa" in loc
        assert "Hybrid" in loc

    def test_extracts_technologies_lowercase(self):
        results = self._parse([SAMPLE_OFFER])
        techs = results[0].technologies
        assert "php 8" in techs
        assert "laravel" in techs
        assert "docker" in techs

    def test_extracts_seniority(self):
        results = self._parse([SAMPLE_OFFER])
        assert results[0].seniority == "senior"

    def test_extracts_seniority_mid(self):
        results = self._parse([SAMPLE_OFFER_2])
        assert results[0].seniority == "mid"

    def test_deduplicates_by_slug(self):
        """Same slug appearing twice should produce one offer."""
        results = self._parse([SAMPLE_OFFER, SAMPLE_OFFER])
        assert len(results) == 1

    def test_parses_multiple_offers(self):
        results = self._parse([SAMPLE_OFFER, SAMPLE_OFFER_2])
        assert len(results) == 2
        slugs = {o.url.split("/")[-1] for o in results}
        assert "codewave-senior-php-developer-wroclaw-php" in slugs
        assert "acme-mid-laravel-dev-warszawa" in slugs

    def test_fallback_to_dom_when_no_rsc(self):
        """No __next_f script → falls back to DOM, returns empty (no DOM cards)."""
        html = "<html><body><p>No RSC here</p></body></html>"
        results = self.adapter._parse_html(html)
        assert results == []

    def test_offer_without_title_is_skipped(self):
        bad = {**SAMPLE_OFFER, "slug": "no-title-offer"}
        del bad["title"]
        # RSC block without title field should be skipped
        chunk = _make_rsc_chunk([bad])
        html = _wrap_in_script(chunk)
        results = self.adapter._parse_html(html)
        assert all(
            o.url != "https://justjoin.it/job-offer/no-title-offer" for o in results
        )

    def test_source_name_is_justjoin(self):
        results = self._parse([SAMPLE_OFFER])
        assert results[0].source == "justjoin"
