# job_search/discovery/adapters/pracuj.py
"""
Pracuj.pl scraper adapter (it.pracuj.pl — IT-focused subdomain).

Uses Playwright to render the SSR Next.js pages, then extracts structured
job offer data from the embedded __NEXT_DATA__ JSON (React Query cache).
No separate API calls needed — all data is pre-rendered in the page.

URL pattern:
    https://it.pracuj.pl/praca/{keyword};kw/ostatnie%207%20dni;p,{page}?et=17%2C4%2C18

Filters:
    et=17,4,18  — employment types: B2B, UoP, other
    ostatnie 7 dni — last 7 days (keeps results fresh)

Note: salaryDisplayText is often empty; salary is stored as-is when present
(hourly PLN rate, e.g. "130–140 zł netto (+VAT) / godz.").
"""

import asyncio
import json
import logging
import re
from datetime import datetime, timezone

from bs4 import BeautifulSoup
from playwright.async_api import async_playwright

from job_search.discovery.adapters.base import BaseAdapter
from job_search.discovery.adapters._salary import parse_salary
from job_search.discovery.schema import JobOffer

logger = logging.getLogger("discovery")

BASE_URL = "https://it.pracuj.pl"

# Search keywords — each paginated up to MAX_PAGES
PRACUJ_KEYWORDS = [
    "php",
    "laravel",
    "symfony",
]

MAX_PAGES = 5  # safety cap; each page yields up to 15 grouped offers

# Map Polish position level strings → normalised seniority
_SENIORITY_MAP: dict[str, str] = {
    "junior": "junior",
    "mid": "mid",
    "regular": "mid",
    "senior": "senior",
    "starszy": "senior",
    "młodszy": "junior",
    "lead": "senior",
    "principal": "senior",
}

# Map Polish workModes strings → remote_mode
_WORK_MODE_MAP: dict[str, str] = {
    "praca zdalna": "remote",
    "praca hybrydowa": "hybrid",
    "praca stacjonarna": "office",
}


def _build_url(keyword: str, page: int) -> str:
    kw = keyword.replace(" ", "%20")
    return f"{BASE_URL}/praca/{kw};kw/ostatnie%207%20dni;p,{page}?et=17%2C4%2C18"


def _map_seniority(position_levels: list[str]) -> str:
    """Derive normalised seniority from the list of Polish level strings."""
    combined = " ".join(position_levels).lower()
    for key, val in _SENIORITY_MAP.items():
        if key in combined:
            return val
    return ""


def _map_work_mode(work_modes: list[str]) -> str:
    """Derive remote_mode from the list of Polish workMode strings."""
    for wm in work_modes:
        mapped = _WORK_MODE_MAP.get(wm.lower())
        if mapped:
            return mapped
    return ""


def _extract_groups(html: str) -> tuple[list[dict], int]:
    """
    Parse __NEXT_DATA__ from rendered HTML.

    Returns (groupedOffers list, total offer count).
    """
    soup = BeautifulSoup(html, "lxml")
    nd_tag = soup.find("script", id="__NEXT_DATA__")
    if not nd_tag:
        return [], 0

    try:
        data = json.loads(nd_tag.string)
    except json.JSONDecodeError:
        logger.warning("Pracuj: failed to parse __NEXT_DATA__")
        return [], 0

    queries = (
        data.get("props", {})
        .get("pageProps", {})
        .get("dehydratedState", {})
        .get("queries", [])
    )

    for q in queries:
        if q.get("queryKey", [None])[0] == "jobOffers":
            offers_data = q.get("state", {}).get("data", {})
            groups = offers_data.get("groupedOffers", [])
            total = offers_data.get("offersTotalCount", 0)
            return groups, total

    return [], 0


def _build_offer(group: dict, now: str) -> JobOffer | None:
    """Convert a groupedOffer dict into a JobOffer."""
    title = group.get("jobTitle", "").strip()
    if not title:
        return None

    company = group.get("companyName", "Unknown").strip()

    # URL — first child offer's absolute URI
    child_offers = group.get("offers", [])
    url = child_offers[0].get("offerAbsoluteUri", "") if child_offers else ""
    if not url:
        return None

    # Salary
    salary_raw = group.get("salaryDisplayText", "").strip()
    # Clean non-breaking spaces and normalise
    salary_raw = salary_raw.replace("\u00a0", " ").replace("  ", " ")
    sal_min, sal_max, sal_unit = parse_salary(salary_raw)

    # Technologies
    technologies = [t.strip() for t in group.get("technologies", []) if t.strip()]

    # Seniority
    seniority = _map_seniority(group.get("positionLevels", []))

    # Remote mode
    remote_mode = _map_work_mode(group.get("workModes", []))

    # Location — from first child offer's displayWorkplace
    location = ""
    if child_offers:
        location = child_offers[0].get("displayWorkplace", "").strip()
    if group.get("isRemoteWorkAllowed") and not location:
        location = "Cała Polska"

    # Employment type — from typesOfContract
    contracts = group.get("typesOfContract", [])
    employment_type = ", ".join(contracts) if contracts else ""

    return JobOffer(
        source="pracuj",
        scraped_at=now,
        title=title,
        company=company,
        url=url,
        location=location,
        remote_mode=remote_mode,
        employment_type=employment_type,
        salary_raw=salary_raw,
        salary_min=sal_min,
        salary_max=sal_max,
        salary_unit=sal_unit,
        seniority=seniority,
        technologies=technologies,
    )


async def _scrape_async() -> list[JobOffer]:
    offers: list[JobOffer] = []
    seen_urls: set[str] = set()
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            viewport={"width": 1280, "height": 800},
            user_agent=(
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
            ),
        )

        for keyword in PRACUJ_KEYWORDS:
            logger.info("Pracuj: scraping keyword=%r", keyword)

            for page_num in range(1, MAX_PAGES + 1):
                url = _build_url(keyword, page_num)
                page = await context.new_page()
                try:
                    await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
                    await page.wait_for_timeout(2000)
                    html = await page.content()
                finally:
                    await page.close()

                groups, total = _extract_groups(html)
                logger.info(
                    "  page %d: %d groups (total=%d)", page_num, len(groups), total
                )

                if not groups:
                    break

                for group in groups:
                    offer = _build_offer(group, now)
                    if offer and offer.url not in seen_urls:
                        seen_urls.add(offer.url)
                        offers.append(offer)

                # Stop if we've consumed all pages
                # Each page shows up to 15 groups; total tells us how many exist
                fetched_so_far = page_num * 15
                if len(groups) < 15 or fetched_so_far >= total:
                    break

        await browser.close()

    logger.info("Pracuj: collected %d unique offers", len(offers))
    return offers


class PracujAdapter(BaseAdapter):
    source_name = "pracuj"

    def fetch(self) -> list[JobOffer]:
        return asyncio.run(_scrape_async())
