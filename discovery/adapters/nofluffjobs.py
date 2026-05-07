# job_search/discovery/adapters/nofluffjobs.py
"""
No Fluff Jobs scraper adapter.

Uses crawl4ai (Playwright-based) to render the page, handles the GDPR
consent popup, then clicks "Load more" until all results are shown.
"""

import asyncio
import logging
import re
from datetime import datetime, timezone

from job_search.discovery.adapters.base import BaseAdapter
from job_search.discovery.adapters._salary import parse_salary
from job_search.discovery.schema import JobOffer

logger = logging.getLogger("discovery")

NFJ_URLS = [
    # Backend (remote + Poznań), senior — broad net
    "https://nofluffjobs.com/pl/backend?criteria=city%3Dpoznan,remote%3Dyes,seniority%3Dsenior",
    # PHP-specific, fully remote, senior
    "https://nofluffjobs.com/pl/php?criteria=remote%3Dyes,seniority%3Dsenior",
    # PHP-specific, fully remote, mid (also relevant for Piotr)
    "https://nofluffjobs.com/pl/php?criteria=remote%3Dyes,seniority%3Dmid",
]
LOAD_MORE_PAUSE = 2.0
MAX_LOAD_MORE = 10


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _parse_seniority(text: str) -> str:
    t = text.lower()
    if "junior" in t:
        return "junior"
    if "senior" in t or "lead" in t:
        return "senior"
    if "mid" in t or "regular" in t or "specialist" in t:
        return "mid"
    return "unknown"


def _parse_remote_mode(text: str) -> str:
    t = text.lower()
    if "remote" in t or "zdaln" in t:
        return "remote"
    if "hybrid" in t or "hybryd" in t:
        return "hybrid"
    return "office"


class NoFluffJobsAdapter(BaseAdapter):
    source_name = "nofluffjobs"

    def fetch(self) -> list[JobOffer]:
        return asyncio.run(self._fetch_async())

    async def _fetch_async(self) -> list[JobOffer]:
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            logger.error(
                "playwright not installed — run: pip install playwright && playwright install chromium"
            )
            return []

        all_offers: list[JobOffer] = []
        seen_urls: set[str] = set()

        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True)
            context = await browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
                )
            )
            page = await context.new_page()

            for url in NFJ_URLS:
                logger.info("Fetching No Fluff Jobs: %s", url)
                try:
                    await page.goto(url, wait_until="domcontentloaded", timeout=30000)
                    # Wait for at least one job card to appear before interacting
                    await page.wait_for_selector("a[href*='/pl/job/']", timeout=15000)
                except Exception as e:
                    logger.warning(
                        "NFJ goto timeout/error (%s): %s — proceeding", url, e
                    )

                # Dismiss cookie/GDPR popup if present
                for btn_text in ["Akceptuj", "Zgadzam", "Accept", "akceptuj"]:
                    try:
                        btn = page.locator(f"button:has-text('{btn_text}')").first
                        if await btn.is_visible(timeout=1500):
                            await btn.click()
                            await page.wait_for_timeout(500)
                            break
                    except Exception:
                        pass

                # Click "Pokaż kolejne oferty" until it disappears or MAX rounds
                for _ in range(MAX_LOAD_MORE):
                    try:
                        btn = page.locator("button:has-text('kolejne')").first
                        if not await btn.is_visible(timeout=2000):
                            break
                        await btn.click()
                        await page.wait_for_timeout(int(LOAD_MORE_PAUSE * 1000))
                    except Exception:
                        break

                html = await page.content()
                offers = self._parse_html(html)
                for offer in offers:
                    if offer.url not in seen_urls:
                        seen_urls.add(offer.url)
                        all_offers.append(offer)

            await browser.close()

        logger.info(
            "NoFluffJobs: collected %d unique offers across %d URLs",
            len(all_offers),
            len(NFJ_URLS),
        )
        return all_offers

    def _parse_html(self, html: str) -> list[JobOffer]:
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(html, "lxml")
        offers: list[JobOffer] = []
        scraped_at = _now_iso()

        # NFJ offer cards are linked via <a href="/pl/job/...">
        seen_urls: set[str] = set()
        for link in soup.find_all("a", href=re.compile(r"/pl/job/")):
            try:
                offer = self._parse_card(link, scraped_at)
                if offer and offer.url not in seen_urls:
                    seen_urls.add(offer.url)
                    offers.append(offer)
            except Exception as e:
                logger.debug("Skipped malformed NFJ card: %s", e)

        logger.info("NoFluffJobs: parsed %d raw offers", len(offers))
        return offers

    def _parse_card(self, link, scraped_at: str) -> JobOffer | None:
        href = link["href"]
        url = href if href.startswith("http") else f"https://nofluffjobs.com{href}"

        # Remove badge elements before text extraction
        for badge in link.find_all(string=re.compile(r"^\s*(NOWA|NEW|TOP)\s*$")):
            if badge.parent:
                badge.parent.decompose()

        # Title — h3 with data-cy or class
        title_el = link.find("h3")
        if not title_el:
            return None
        title = title_el.get_text(strip=True)

        # Company — <h4 class="company-name"> (reliable NFJ selector)
        company = "Unknown"
        company_el = link.find("h4", class_="company-name")
        if company_el:
            company = company_el.get_text(strip=True)

        # Salary — dedicated element with data-cy; avoids tech-tag contamination
        salary_raw = ""
        salary_el = link.find(
            "span", attrs={"data-cy": "salary ranges on the job offer listing"}
        )
        if salary_el:
            salary_raw = salary_el.get_text(" ", strip=True)
            # Normalise whitespace and non-breaking spaces
            salary_raw = re.sub(r"[\s\u00a0]+", " ", salary_raw).strip()

        salary_min, salary_max, salary_unit = parse_salary(salary_raw)

        # Technologies — dedicated spans with data-cy; no location/seniority noise
        technologies: list[str] = []
        for span in link.find_all(
            "span", attrs={"data-cy": "category name on the job offer listing"}
        ):
            txt = span.get_text(strip=True).lower()
            if txt and txt not in technologies:
                technologies.append(txt)

        # Location — city element contains two spans: the city name and "+N" count
        # We want only the first (city/remote) span, not the "+N" indicator.
        location = "Unknown"
        remote_mode = "unknown"
        city_el = link.find(attrs={"data-cy": "location on the job offer listing"})
        if city_el:
            # Gather non-empty inline spans (skip icon SVG containers)
            loc_spans = [
                s.get_text(strip=True)
                for s in city_el.find_all("span")
                if s.get_text(strip=True) and not s.get_text(strip=True).startswith("+")
            ]
            if loc_spans:
                location = loc_spans[0]
                remote_mode = _parse_remote_mode(location)

        # Seniority
        seniority = _parse_seniority(title)
        if seniority == "unknown":
            # Try all_texts fallback
            for el in link.find_all(["span", "p", "div"]):
                txt = el.get_text(strip=True)
                seniority = _parse_seniority(txt)
                if seniority != "unknown":
                    break

        # Employment type — NFJ doesn't always show it in the card; best-effort
        employment_type = "unknown"
        for el in link.find_all(["span", "p", "div", "li"]):
            t = el.get_text(strip=True).lower()
            if "b2b" in t:
                employment_type = "b2b"
                break
            if "uop" in t or "umowa o pracę" in t:
                employment_type = "uop"
                break

        return JobOffer(
            source=self.source_name,
            scraped_at=scraped_at,
            company=company,
            title=title,
            url=url,
            location=location,
            remote_mode=remote_mode,
            employment_type=employment_type,
            salary_raw=salary_raw,
            salary_min=salary_min,
            salary_max=salary_max,
            salary_unit=salary_unit,
            seniority=seniority,
            technologies=technologies[:20],
            matched_lane="",
            match_score=0,
            match_reasons=[],
            rejection_flags=[],
            is_seen_before=False,
        )
