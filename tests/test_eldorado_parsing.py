# job_search/tests/test_eldorado_parsing.py
"""
Regression tests for Eldorado article parser.
Verifies that tech labels never leak into location and real city is preserved.
"""

from bs4 import BeautifulSoup
from job_search.discovery.adapters.eldorado import _parse_article, _parse_html


def _make_article_html(
    title: str = "Senior PHP Developer",
    company: str = "TestCo",
    salary: str = "22 000 – 26 000 PLN",
    location_text: str = "",
    badges: list[str] | None = None,
    url_slug: str = "test-offer",
) -> str:
    """Build minimal article HTML matching the Eldorado card structure."""
    badge_html = ""
    if badges:
        for b in badges:
            badge_html += f'<span class="rounded-md border px-2 py-0.5">{b}</span>'

    location_html = ""
    if location_text:
        location_html = f'<span class="shrink-0"><span>{location_text}</span></span>'

    return f"""
    <a href="/praca/{url_slug}">
      <article>
        <h3>{title}</h3>
        <span class="truncate">{company}</span>
        <span class="text-green-600">{salary}</span>
        {location_html}
        {badge_html}
      </article>
    </a>
    """


def _parse(html: str) -> dict | None:
    soup = BeautifulSoup(html, "html.parser")
    article = soup.find("article")
    return _parse_article(article)


# --- Location never contains tech labels ---


def test_php_badge_not_used_as_location():
    html = _make_article_html(badges=["PHP", "Senior", "Zdalnie"])
    result = _parse(html)
    assert result is not None
    assert result["location"] != "PHP"
    assert result["location"] != "php"


def test_nodejs_badge_not_used_as_location():
    html = _make_article_html(badges=["Node.js", "Senior", "Zdalnie"])
    result = _parse(html)
    assert result is not None
    assert result["location"].lower() != "node.js"


def test_multiple_tech_badges_not_used_as_location():
    """A badge set with PHP, Node.js, Senior, Remote must not produce location=PHP."""
    html = _make_article_html(badges=["PHP", "Node.js", "Senior", "Zdalnie"])
    result = _parse(html)
    assert result is not None
    assert result["location"] not in ("PHP", "Node.js", "Senior", "Zdalnie")


def test_remote_badge_sets_remote_mode_not_location():
    html = _make_article_html(badges=["PHP", "Zdalnie"])
    result = _parse(html)
    assert result is not None
    assert result["remote_mode"] == "remote"
    assert result["location"] != "Zdalnie"


# --- Real location is preserved ---


def test_real_city_is_extracted():
    html = _make_article_html(
        location_text="Poznań",
        badges=["PHP", "Senior", "Hybryda"],
    )
    result = _parse(html)
    assert result is not None
    assert result["location"] == "Poznań"


def test_location_empty_when_only_badges_present():
    """If no real city span, location should be empty string (not a badge text)."""
    html = _make_article_html(badges=["PHP", "Laravel", "Senior", "Zdalnie"])
    result = _parse(html)
    assert result is not None
    assert result["location"] == ""


# --- Tech and seniority extracted correctly ---


def test_techs_extracted_from_badges():
    html = _make_article_html(badges=["PHP", "Laravel", "MySQL", "Senior", "Zdalnie"])
    result = _parse(html)
    assert result is not None
    assert "PHP" in result["technologies"]
    assert "Laravel" in result["technologies"]
    assert "MySQL" in result["technologies"]


def test_seniority_extracted_from_badges():
    html = _make_article_html(badges=["PHP", "Senior", "Zdalnie"])
    result = _parse(html)
    assert result is not None
    assert result["seniority"] == "senior"
