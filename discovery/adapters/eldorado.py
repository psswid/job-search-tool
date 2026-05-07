# job_search/discovery/adapters/eldorado.py
"""
CzyJestEldorado.pl scraper adapter.

Uses Playwright to render search result pages (Next.js / RSC app).
Paginates through each search URL collecting job cards, then parses
them from the rendered HTML with BeautifulSoup.

URL pattern:
    /search?q={query}&workMode[]=remote&seniority[]={level}&page={n}

Each page returns up to 25 job cards inside <article> elements.
"""

import asyncio
import logging
import re
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse, urlunparse

from bs4 import BeautifulSoup
from playwright.async_api import async_playwright

from job_search.discovery.adapters.base import BaseAdapter
from job_search.discovery.adapters._salary import parse_salary
from job_search.discovery.schema import JobOffer

logger = logging.getLogger("discovery")

BASE_URL = "https://czyjesteldorado.pl"

# Search queries to run — each will be paginated fully
ELDORADO_SEARCHES = [
    {"q": "php laravel", "workMode": "remote", "seniority": "senior"},
    {"q": "php laravel", "workMode": "remote", "seniority": "mid"},
    {"q": "php symfony", "workMode": "remote", "seniority": "senior"},
    {"q": "backend php", "workMode": "remote", "seniority": "senior"},
]

MAX_PAGES = 10  # safety cap per search

_SENIORITY_WORDS = {"junior", "mid", "senior", "staff", "lead", "intern"}
_REMOTE_WORDS = {"zdalnie", "remote"}
_HYBRID_WORDS = {"hybryda", "hybrid"}


def _build_url(params: dict, page: int) -> str:
    q = params["q"].replace(" ", "+")
    wm = params["workMode"]
    sn = params["seniority"]
    return (
        f"{BASE_URL}/search?q={q}&workMode%5B%5D={wm}&seniority%5B%5D={sn}&page={page}"
    )


def _clean_offer_url(href: str) -> str:
    """Strip tracking ctx param and make absolute."""
    parsed = urlparse(urljoin(BASE_URL, href))
    # Drop query string (ctx= tracking param)
    clean = urlunparse(parsed._replace(query=""))
    return clean


def _parse_badges(article) -> tuple[list[str], str, str]:
    """
    Extract tech badges, remote_mode, and seniority from badge spans.

    Badge spans share the class pattern: rounded-md border px-2 py-0.5
    We classify each badge by its text:
      - remote mode: Zdalnie / Hybryda / On-site
      - seniority:   Junior / Mid / Senior / Staff
      - rest:        technologies
    """
    techs: list[str] = []
    remote_mode = ""
    seniority = ""

    for span in article.find_all(
        "span",
        class_=lambda c: c and "rounded-md" in c and "border" in c and "px-2" in c,
    ):
        txt = span.get_text(strip=True)
        if not txt:
            continue
        low = txt.lower()
        if low in _REMOTE_WORDS:
            remote_mode = "remote"
        elif low in _HYBRID_WORDS:
            remote_mode = "hybrid"
        elif low == "on-site":
            remote_mode = "office"
        elif low in _SENIORITY_WORDS:
            seniority = low
        else:
            techs.append(txt)

    return techs, remote_mode, seniority


def _parse_article(article) -> dict | None:
    """Parse a single <article> job card into a raw dict."""
    # Title — first h3; use separator to avoid mark-tag concat like "SeniorPHP"
    h3 = article.find("h3")
    if not h3:
        return None
    title = re.sub(r"\s+", " ", h3.get_text(separator=" ", strip=True))

    # URL — nearest ancestor <a href="/praca/...">
    link = article.find_parent("a", href=lambda h: h and "/praca/" in h)
    url = _clean_offer_url(link["href"]) if link else ""

    # Salary — first green span
    salary_el = article.find("span", class_=lambda c: c and "text-green" in " ".join(c))
    salary_raw = salary_el.get_text(strip=True) if salary_el else ""

    # Company — first span with truncate class
    company_span = article.find("span", class_=lambda c: c and "truncate" in c)
    company = company_span.get_text(strip=True) if company_span else "Unknown"

    # Parse badges first so we can exclude their texts from location
    techs, remote_mode, seniority = _parse_badges(article)
    tech_texts_lower = {t.lower() for t in techs}

    # Location — sibling span right after company (second span.shrink-0 area)
    # In the desktop section, city is in a span.shrink-0 > span
    # Exclude: badge texts (remote/hybrid/seniority/tech labels) and "+" counts
    location = ""
    shrink_spans = article.find_all("span", class_=lambda c: c and "shrink-0" in c)
    for sp in shrink_spans:
        txt = sp.get_text(strip=True)
        low = txt.lower()
        # Skip if it looks like a badge (e.g. "Zdalnie", "Senior", "PHP", "Node.js")
        if (
            txt
            and low not in _REMOTE_WORDS
            and low not in _HYBRID_WORDS
            and low not in _SENIORITY_WORDS
            and low not in tech_texts_lower  # exclude tech labels
            and "+" not in txt
        ):
            location = txt
            break

    return {
        "title": title,
        "url": url,
        "salary_raw": salary_raw,
        "company": company,
        "location": location,
        "remote_mode": remote_mode,
        "seniority": seniority,
        "technologies": techs,
    }


def _parse_html(html: str) -> list[dict]:
    """Extract all job offer dicts from a rendered search results page."""
    soup = BeautifulSoup(html, "html.parser")
    articles = soup.find_all("article")
    results = []
    seen_urls: set[str] = set()
    for art in articles:
        parsed = _parse_article(art)
        if parsed and parsed["url"] and parsed["url"] not in seen_urls:
            seen_urls.add(parsed["url"])
            results.append(parsed)
    return results


def _has_more_pages(html: str, current_page: int) -> bool:
    """Return True if the result count header indicates more pages exist."""
    soup = BeautifulSoup(html, "html.parser")
    body_text = soup.get_text()
    m = re.search(r"strona\s+(\d+)\s+z\s+(\d+)", body_text)
    if m:
        total = int(m.group(2))
        return current_page < total
    return False


async def _scrape_async() -> list[JobOffer]:
    offers: list[JobOffer] = []
    seen_urls: set[str] = set()
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": 1280, "height": 800})

        for params in ELDORADO_SEARCHES:
            logger.info(
                "Eldorado: scraping q=%r seniority=%s",
                params["q"],
                params["seniority"],
            )
            for page_num in range(1, MAX_PAGES + 1):
                url = _build_url(params, page_num)
                page = await context.new_page()
                try:
                    await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
                    await page.wait_for_timeout(1500)
                    html = await page.content()
                finally:
                    await page.close()

                raw_cards = _parse_html(html)
                logger.info("  page %d: %d cards", page_num, len(raw_cards))

                for card in raw_cards:
                    if card["url"] in seen_urls:
                        continue
                    seen_urls.add(card["url"])

                    sal_min, sal_max, sal_unit = parse_salary(card["salary_raw"])
                    offers.append(
                        JobOffer(
                            source="eldorado",
                            scraped_at=now,
                            title=card["title"],
                            company=card["company"],
                            url=card["url"],
                            location=card["location"],
                            remote_mode=card["remote_mode"],
                            employment_type="",
                            salary_raw=card["salary_raw"],
                            salary_min=sal_min,
                            salary_max=sal_max,
                            salary_unit=sal_unit,
                            seniority=card["seniority"],
                            technologies=card["technologies"],
                        )
                    )

                if not _has_more_pages(html, page_num) or not raw_cards:
                    break

        await browser.close()

    logger.info("Eldorado: collected %d unique offers", len(offers))
    return offers


class EldoradoAdapter(BaseAdapter):
    source_name = "eldorado"

    def fetch(self) -> list[JobOffer]:
        return asyncio.run(_scrape_async())
