# job_search/discovery/adapters/solidjobs.py
"""
Solid.Jobs scraper adapter.

Uses Playwright to render filtered search pages (Angular SPA), then parses
the rendered HTML with BeautifulSoup.

URL pattern:
    /offers/it;categories=Programista;subcategories={sub};remotePossible={remote};experiences={exp}

Semicolon-separated path segments carry all filter values.
All offers on Solid.Jobs have explicit salary ranges (PLN).
"""

import asyncio
import logging
import re
from datetime import datetime, timezone

from bs4 import BeautifulSoup
from playwright.async_api import async_playwright

from job_search.discovery.adapters.base import BaseAdapter
from job_search.discovery.adapters._salary import parse_salary
from job_search.discovery.schema import JobOffer

logger = logging.getLogger("discovery")

BASE_URL = "https://solid.jobs"

# Search URLs to scrape
SOLID_URLS = [
    # PHP remote senior
    f"{BASE_URL}/offers/it;categories=Programista;subcategories=PHP;remotePossible=Zdalnie;experiences=Senior",
    # PHP remote mid (regular)
    f"{BASE_URL}/offers/it;categories=Programista;subcategories=PHP;remotePossible=Zdalnie;experiences=Regular",
]

# Seniority label mapping from card CSS class (e.g. "left-senior")
_SENIORITY_MAP = {
    "junior": "junior",
    "regular": "mid",
    "senior": "senior",
    "lead": "senior",
    "manager": "senior",
}


def _parse_item(item) -> dict | None:
    """Parse a single <sj-offer-list-item> element into a raw dict."""
    # The card anchor contains href, seniority class
    a = item.find("a", class_="card")
    if not a:
        return None

    href = a.get("href", "")
    url = f"{BASE_URL}{href}" if href.startswith("/") else href

    # Seniority from class like "left-senior", "left-regular"
    card_classes = a.get("class", [])
    seniority_raw = next(
        (c.replace("left-", "") for c in card_classes if c.startswith("left-")), ""
    )
    seniority = _SENIORITY_MAP.get(seniority_raw, seniority_raw)

    # Title — h2 inside the card
    h2 = item.find("h2")
    if not h2:
        return None
    title = re.sub(r"\s+", " ", h2.get_text(strip=True))

    # Company — span following fa-buildings icon
    buildings_icon = item.find("i", class_=lambda c: c and "fa-buildings" in c)
    company = "Unknown"
    if buildings_icon:
        span = buildings_icon.find_next("span")
        if span:
            company = span.get_text(strip=True)

    # Location — first span following fa-location-dot icon (desktop label)
    location = ""
    loc_icon = item.find("i", class_=lambda c: c and "fa-location-dot" in c)
    if loc_icon:
        span = loc_icon.find_next("span")
        if span:
            location = span.get_text(strip=True)

    # Salary — sj-salary-display component text
    sal_el = item.find("sj-salary-display")
    salary_raw = sal_el.get_text(strip=True) if sal_el else ""
    # Clean up exchange icon text artefact (e.g. " ⇄" or "PLN " suffix junk)
    # The text is like "22.0k–30.0k PLN " — strip non-salary suffix chars
    salary_raw = re.sub(r"[\u21c4\u21d4\u2194]+.*$", "", salary_raw).strip()

    # Technologies — solidjobs-skill-display components
    technologies = [
        s.get_text(strip=True).lstrip("#")
        for s in item.find_all("solidjobs-skill-display")
        if s.get_text(strip=True)
    ]

    # Remote mode — infer from location text
    loc_lower = location.lower()
    if "zdalnie" in loc_lower or "remote" in loc_lower:
        remote_mode = "remote"
    elif "hybr" in loc_lower:
        remote_mode = "hybrid"
    else:
        remote_mode = "office"

    return {
        "title": title,
        "url": url,
        "salary_raw": salary_raw,
        "company": company,
        "location": location,
        "remote_mode": remote_mode,
        "seniority": seniority,
        "technologies": technologies,
    }


def _parse_html(html: str) -> list[dict]:
    """Extract all job offer dicts from a rendered Solid.Jobs listing page."""
    soup = BeautifulSoup(html, "lxml")
    items = soup.find_all("sj-offer-list-item")
    results = []
    seen_urls: set[str] = set()
    for item in items:
        parsed = _parse_item(item)
        if parsed and parsed["url"] and parsed["url"] not in seen_urls:
            seen_urls.add(parsed["url"])
            results.append(parsed)
    return results


async def _scrape_async() -> list[JobOffer]:
    offers: list[JobOffer] = []
    seen_urls: set[str] = set()
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": 1280, "height": 800})

        for url in SOLID_URLS:
            logger.info("SolidJobs: scraping %s", url)
            page = await context.new_page()
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
                # Wait for Angular to render offer items
                try:
                    await page.wait_for_selector("sj-offer-list-item", timeout=15_000)
                except Exception:
                    logger.warning("SolidJobs: no offer items found for %s", url)
                    continue
                html = await page.content()
            finally:
                await page.close()

            raw_cards = _parse_html(html)
            logger.info("  %d unique cards", len(raw_cards))

            for card in raw_cards:
                if card["url"] in seen_urls:
                    continue
                seen_urls.add(card["url"])

                sal_min, sal_max, sal_unit = parse_salary(card["salary_raw"])
                offers.append(
                    JobOffer(
                        source="solidjobs",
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

        await browser.close()

    logger.info("SolidJobs: collected %d unique offers", len(offers))
    return offers


class SolidJobsAdapter(BaseAdapter):
    source_name = "solidjobs"

    def fetch(self) -> list[JobOffer]:
        return asyncio.run(_scrape_async())
