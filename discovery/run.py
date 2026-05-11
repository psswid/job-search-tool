# job_search/discovery/run.py
"""
Main orchestrator — run with:
    python -m job_search.discovery.run

Steps:
1. Set up logging
2. Load seen-offer history
3. Scrape each adapter (JustJoin IT, No Fluff Jobs)
4. Mark new vs. seen offers
5. Score all offers
6. Export CSVs
7. Save updated seen history
"""

import logging
import sys

from job_search.discovery.logger import setup_logger as setup_logging
from job_search.discovery import config
from job_search.discovery.history import load_seen, save_seen, is_seen, mark_seen
from job_search.discovery.schema import JobOffer
from job_search.discovery.exporter import export
from job_search.discovery.deduplication import deduplicate
from job_search.scoring.engine import score_offer
from job_search.discovery.adapters.justjoin import JustJoinAdapter
from job_search.discovery.adapters.nofluffjobs import NoFluffJobsAdapter
from job_search.discovery.adapters.eldorado import EldoradoAdapter
from job_search.discovery.adapters.solidjobs import SolidJobsAdapter
from job_search.discovery.adapters.pracuj import PracujAdapter

logger = logging.getLogger("discovery")


def run() -> None:
    setup_logging()
    logger.info("=== Job Discovery Run Started ===")

    seen = load_seen(config.SEEN_HISTORY_FILE)
    logger.info("Loaded %d previously seen offers", len(seen))

    adapters = [
        JustJoinAdapter(),
        NoFluffJobsAdapter(),
        EldoradoAdapter(),
        SolidJobsAdapter(),
        PracujAdapter(),
    ]

    raw_offers: list[JobOffer] = []
    for adapter in adapters:
        try:
            offers = adapter.fetch()
            logger.info("%s returned %d offers", adapter.source_name, len(offers))
            raw_offers.extend(offers)
        except Exception as e:
            logger.error("Adapter %s failed: %s", adapter.source_name, e, exc_info=True)

    if not raw_offers:
        logger.warning("No offers fetched — aborting export")
        return

    # Deduplicate across sources (same company+title or same company+salary)
    raw_offers = deduplicate(raw_offers)

    # Mark seen / new
    for offer in raw_offers:
        if is_seen(offer.url, seen):
            offer.is_seen_before = True
        else:
            mark_seen(offer.url, seen)

    new_count = sum(1 for o in raw_offers if not o.is_seen_before)
    logger.info(
        "Total raw offers: %d (%d new, %d already seen)",
        len(raw_offers),
        new_count,
        len(raw_offers) - new_count,
    )

    # Score all offers
    scored_offers = [score_offer(o) for o in raw_offers]

    # Export CSVs
    export(scored_offers)

    # Persist updated seen history
    save_seen(seen, config.SEEN_HISTORY_FILE)
    logger.info("=== Run Complete ===")

    # Print summary to stdout
    a_count = sum(1 for o in scored_offers if o.matched_lane == "A-core")
    b_count = sum(1 for o in scored_offers if o.matched_lane == "B-expand")
    c_count = sum(1 for o in scored_offers if o.matched_lane == "C-selective")
    reject_count = sum(1 for o in scored_offers if o.matched_lane == "Reject")

    print(f"\n{'=' * 50}")
    print(f"  Job Discovery Complete")
    print(f"{'=' * 50}")
    print(f"  Total scraped : {len(scored_offers)}")
    print(f"  New this run  : {new_count}")
    print(f"  A-core (80+)  : {a_count}")
    print(f"  B-expand (60+): {b_count}")
    print(f"  C-selective   : {c_count}")
    print(f"  Rejected      : {reject_count}")
    print(f"{'=' * 50}")
    print(f"  Outputs:")
    print(f"    {config.OUTPUT_MATCHED}")
    print(f"    {config.OUTPUT_TOP}")
    print(f"{'=' * 50}\n")


if __name__ == "__main__":
    run()
