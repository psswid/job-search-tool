# job_search/discovery/adapters/justjoin.py
"""
JustJoin IT scraper adapter.

Uses crawl4ai (Playwright-based) to render the SPA, then extracts offers
from the Next.js RSC payload embedded in self.__next_f.push(...) script tags.

The RSC payload contains a JSON array under "data":[...] with all matching
offers — far more complete than the DOM's virtual-scroll view (~10 offers).
Each offer object has: companyName, title, slug, workplaceType, city,
employmentTypes (PLN salary + contract type), experienceLevel, requiredSkills.

Fallback: if no RSC payload / "data" array is found, parses DOM offer cards.
"""

import asyncio
import json
import logging
import re
from datetime import datetime, timezone

from job_search.discovery.adapters.base import BaseAdapter
from job_search.discovery.adapters._salary import parse_salary
from job_search.discovery.schema import JobOffer

logger = logging.getLogger("discovery")

JUSTJOIN_URLS = [
    "https://justjoin.it/job-offers/remote/php?employment-type=b2b&workplace=hybrid&orderBy=DESC&sortBy=published",
    "https://justjoin.it/job-offers/remote?employment-type=b2b&workplace=hybrid&keyword=laravel&orderBy=DESC&sortBy=published",
]
RENDER_WAIT = 5.0  # seconds

# JustJoin "experienceLevel" → our seniority vocabulary
_EXPERIENCE_LEVEL_MAP = {
    "junior": "junior",
    "mid": "mid",
    "senior": "senior",
    "expert": "senior",
    "lead": "senior",
    "intern": "junior",
    "trainee": "junior",
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _parse_seniority(text: str) -> str:
    """Fallback: infer seniority from title text."""
    t = text.lower()
    if "junior" in t:
        return "junior"
    if "senior" in t or "lead" in t or "principal" in t:
        return "senior"
    if "mid" in t or "regular" in t:
        return "mid"
    return "unknown"


def _parse_remote_mode(location_text: str) -> str:
    t = location_text.lower()
    if "remote" in t:
        return "remote"
    if "hybrid" in t:
        return "hybrid"
    return "office"


class JustJoinAdapter(BaseAdapter):
    source_name = "justjoin"

    def fetch(self) -> list[JobOffer]:
        return asyncio.run(self._fetch_async())

    async def _fetch_async(self) -> list[JobOffer]:
        try:
            from crawl4ai import AsyncWebCrawler, CrawlerRunConfig, BrowserConfig
        except ImportError:
            logger.error("crawl4ai not installed — run: pip install crawl4ai")
            return []

        browser_cfg = BrowserConfig(
            headless=True,
            verbose=False,
            use_managed_browser=False,
        )
        run_cfg = CrawlerRunConfig(
            delay_before_return_html=RENDER_WAIT,
            page_timeout=60000,
        )

        all_offers: list[JobOffer] = []
        seen_urls: set[str] = set()

        async with AsyncWebCrawler(config=browser_cfg) as crawler:
            for url in JUSTJOIN_URLS:
                logger.info("Fetching JustJoin IT: %s", url)
                result = await crawler.arun(url=url, config=run_cfg)

                if not result.success:
                    logger.error(
                        "JustJoin fetch failed (%s): %s", url, result.error_message
                    )
                    continue

                offers = self._parse_html(result.html)
                if not offers:
                    logger.warning(
                        "JustJoin parsed 0 offers from %s — structure may have changed",
                        url,
                    )
                    continue

                for offer in offers:
                    if offer.url not in seen_urls:
                        seen_urls.add(offer.url)
                        all_offers.append(offer)

        logger.info(
            "JustJoin: collected %d unique offers across %d URLs",
            len(all_offers),
            len(JUSTJOIN_URLS),
        )
        return all_offers

    # ------------------------------------------------------------------
    # RSC payload parsing (primary path)
    # ------------------------------------------------------------------

    def _parse_html(self, html: str) -> list[JobOffer]:
        """Extract offers from Next.js RSC payload; fall back to DOM cards."""
        scraped_at = _now_iso()

        # JustJoin embeds its full offer list in self.__next_f.push([1,"..."]) script tags
        # as a double-escaped JSON string. Extract and unescape all such chunks.
        rsc_chunks = re.findall(
            r'self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)',
            html,
        )

        if rsc_chunks:
            full_text = self._unescape_rsc(rsc_chunks)
            offers = self._parse_rsc(full_text, scraped_at)
            if offers:
                logger.info(
                    "JustJoin: parsed %d raw offers from RSC payload", len(offers)
                )
                return offers
            logger.warning(
                "JustJoin: RSC payload found but no offers array — falling back to DOM"
            )
        else:
            logger.warning("JustJoin: no RSC payload found — falling back to DOM")

        return self._parse_dom(html, scraped_at)

    def _unescape_rsc(self, chunks: list[str]) -> str:
        """Unescape double-escaped JSON strings from __next_f chunks."""
        parts: list[str] = []
        for chunk in chunks:
            try:
                parts.append(json.loads(f'"{chunk}"'))
            except Exception:
                parts.append(
                    chunk.replace('\\"', '"').replace("\\n", "\n").replace("\\\\", "\\")
                )
        return "".join(parts)

    def _parse_rsc(self, text: str, scraped_at: str) -> list[JobOffer]:
        """Parse the "data":[...] JSON array from the unescaped RSC payload.

        JustJoin stores all offers in a JSON array whose first element starts
        with {"applyUrl":... (the first key in every offer object).  We locate
        that array and parse it as proper JSON so every field is available.
        """
        start = text.find('[{"applyUrl"')
        if start == -1:
            logger.debug("JustJoin RSC: no offers array ('[{\"applyUrl\"' not found)")
            return []

        # Extract the balanced JSON array by bracket counting
        arr_str = text[start:]
        depth = 0
        end = len(arr_str)
        for i, ch in enumerate(arr_str):
            if ch == "[":
                depth += 1
            elif ch == "]":
                depth -= 1
                if depth == 0:
                    end = i + 1
                    break
        arr_str = arr_str[:end]

        try:
            raw_offers: list[dict] = json.loads(arr_str)
        except json.JSONDecodeError as e:
            logger.warning("JustJoin RSC: JSON decode failed on offers array: %s", e)
            return []

        offers: list[JobOffer] = []
        seen_slugs: set[str] = set()

        for raw in raw_offers:
            slug = raw.get("slug", "")
            if not slug or slug in seen_slugs:
                continue
            seen_slugs.add(slug)
            offer = self._build_offer(raw, scraped_at)
            if offer:
                offers.append(offer)

        return offers

    def _build_offer(self, raw: dict, scraped_at: str) -> JobOffer | None:
        """Build a JobOffer from a parsed RSC offer dict."""
        slug = raw.get("slug", "")
        # "title" is the display title; "body" is an older alias used on some entries
        title = raw.get("title") or raw.get("body", "")
        if not title:
            return None

        company = raw.get("companyName") or "Unknown"

        # Seniority — use the structured field, fall back to title parsing
        exp_level = (raw.get("experienceLevel") or "").lower()
        seniority = _EXPERIENCE_LEVEL_MAP.get(exp_level) or _parse_seniority(title)

        # Workplace / remote mode
        workplace = (raw.get("workplaceType") or "").lower()
        remote_mode = (
            workplace if workplace in {"remote", "hybrid", "office"} else "unknown"
        )

        # City — prefer first multilocation entry, then top-level city field
        city = raw.get("city") or ""
        multilocation = raw.get("multilocation") or []
        if multilocation and isinstance(multilocation[0], dict):
            city = multilocation[0].get("city") or city

        if remote_mode == "remote" and not city:
            location = "Remote"
        elif city and remote_mode == "hybrid":
            location = f"{city} / Hybrid"
        elif city:
            location = city
        else:
            location = "Unknown"

        # Employment types — use PLN "original" entries only; prefer B2B
        salary_min: float | None = None
        salary_max: float | None = None
        salary_unit = ""
        salary_raw = ""
        employment_type = "unknown"

        et_list: list[dict] = raw.get("employmentTypes") or []
        pln_entries = [
            et
            for et in et_list
            if et.get("currencySource") == "original" and et.get("currency") == "PLN"
        ]
        b2b_entries = [et for et in pln_entries if et.get("type") == "b2b"]
        chosen = (b2b_entries or pln_entries or [None])[0]

        if chosen:
            et_type = chosen.get("type", "")
            employment_type = (
                et_type if et_type in {"b2b", "uop", "mandate_contract"} else "unknown"
            )
            from_val = chosen.get("from")
            to_val = chosen.get("to")
            unit = chosen.get("unit") or "month"
            if from_val is not None and to_val is not None:
                salary_min = float(from_val)
                salary_max = float(to_val)
                salary_unit = unit
                salary_raw = f"{int(salary_min)}–{int(salary_max)} PLN/{salary_unit}"

        # Technologies from requiredSkills (lowercase, consistent with scoring engine)
        technologies = [s.lower() for s in (raw.get("requiredSkills") or [])[:20]]

        return JobOffer(
            source=self.source_name,
            scraped_at=scraped_at,
            company=company,
            title=title,
            url=f"https://justjoin.it/job-offer/{slug}",
            location=location,
            remote_mode=remote_mode,
            employment_type=employment_type,
            salary_raw=salary_raw,
            salary_min=salary_min,
            salary_max=salary_max,
            salary_unit=salary_unit,
            seniority=seniority,
            technologies=technologies,
            matched_lane="",
            match_score=0,
            match_reasons=[],
            rejection_flags=[],
            is_seen_before=False,
        )

    # ------------------------------------------------------------------
    # DOM fallback (original path — ~10 offers from virtual scroll view)
    # ------------------------------------------------------------------

    def _parse_dom(self, html: str, scraped_at: str) -> list[JobOffer]:
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(html, "lxml")
        offers: list[JobOffer] = []

        seen_hrefs: set[str] = set()
        cards = []
        for card in soup.find_all(
            "a", class_="offer-card", href=re.compile(r"/job-offer/")
        ):
            href = card.get("href", "")
            if href and href not in seen_hrefs:
                seen_hrefs.add(href)
                cards.append(card)

        logger.debug("JustJoin DOM fallback: %d unique cards", len(cards))

        for card in cards:
            try:
                offer = self._parse_card(card, scraped_at)
                if offer:
                    offers.append(offer)
            except Exception as e:
                logger.debug("Skipped malformed JJ card: %s", e)

        logger.info("JustJoin DOM fallback: parsed %d raw offers", len(offers))
        return offers

    def _parse_card(self, card, scraped_at: str) -> JobOffer | None:
        href = card["href"]
        url = href if href.startswith("http") else f"https://justjoin.it{href}"

        title_el = card.find("h3")
        if not title_el:
            return None
        title = title_el.get_text(strip=True)

        company_el = card.find("p")
        company = company_el.get_text(strip=True) if company_el else "Unknown"

        all_strings = [s.strip() for s in card.strings if s.strip()]

        salary_raw = ""
        for span in card.find_all("span"):
            txt = span.get_text(strip=True)
            if re.search(r"PLN", txt, re.I) and re.search(r"\d", txt):
                salary_raw = txt
                break

        salary_min, salary_max, salary_unit = parse_salary(salary_raw)

        location = "Unknown"
        remote_mode = "unknown"
        for span in card.find_all("span"):
            txt = span.get_text(strip=True)
            t = txt.lower()
            if any(
                kw in t
                for kw in [
                    "remote",
                    "hybrid",
                    "warszawa",
                    "kraków",
                    "poznań",
                    "wrocław",
                    "gdańsk",
                    "warsaw",
                    "krakow",
                    "poznan",
                    "wroclaw",
                    "gdansk",
                ]
            ):
                location = txt
                remote_mode = _parse_remote_mode(txt)
                break

        seniority = _parse_seniority(title)
        if seniority == "unknown":
            for s in all_strings:
                seniority = _parse_seniority(s)
                if seniority != "unknown":
                    break

        _non_tech = {
            "new",
            "remote",
            "hybrid",
            "office",
            "junior",
            "mid",
            "senior",
            "lead",
            "b2b",
            "uop",
            "pln/month",
            "pln/year",
            "undisclosed salary",
            "undisclosed",
        }
        _salary_pattern = re.compile(r"^[\d\s\u00a0.,–\-]+$")
        _excluded = {
            "New",
            "Remote",
            "Hybrid",
            "Office",
            "PLN/month",
            "PLN/year",
            "PLN",
            location,
        }
        technologies: list[str] = []
        seen_tech: set[str] = set()
        for s in all_strings:
            t = s.lower().strip()
            if (
                2 <= len(t) <= 30
                and t not in _non_tech
                and t not in seen_tech
                and not _salary_pattern.match(s)
                and s not in _excluded
                and s != title
                and s != company
                and re.match(r"^[a-zA-Z][a-zA-Z0-9.+#/ -]*$", s)
            ):
                technologies.append(t)
                seen_tech.add(t)

        employment_type = "unknown"
        for s in all_strings:
            t = s.lower()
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
