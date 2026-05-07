# job_search/discovery/exporter.py
import csv
import logging
from pathlib import Path
from job_search.discovery.schema import JobOffer
from job_search.discovery.config import (
    CSV_FIELDS,
    OUTPUT_MATCHED,
    OUTPUT_TOP,
    SCORE_BAND_A,
)

logger = logging.getLogger("discovery")


def _offer_to_row(offer: JobOffer) -> dict:
    return {
        "source": offer.source,
        "scraped_at": offer.scraped_at,
        "company": offer.company,
        "title": offer.title,
        "url": offer.url,
        "location": offer.location,
        "remote_mode": offer.remote_mode,
        "employment_type": offer.employment_type,
        "salary_raw": offer.salary_raw,
        "salary_min": offer.salary_min if offer.salary_min is not None else "",
        "salary_max": offer.salary_max if offer.salary_max is not None else "",
        "salary_unit": offer.salary_unit,
        "seniority": offer.seniority,
        "technologies": "|".join(
            offer.technologies
        ),  # pipe-separated for CSV readability
        "matched_lane": offer.matched_lane,
        "match_score": offer.match_score,
        "match_reasons": "|".join(offer.match_reasons),
        "rejection_flags": "|".join(offer.rejection_flags),
        "is_seen_before": "yes" if offer.is_seen_before else "no",
    }


def write_csv(offers: list[JobOffer], path: str) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for offer in offers:
            writer.writerow(_offer_to_row(offer))
    logger.info("Wrote %d offers to %s", len(offers), path)


def export(offers: list[JobOffer]) -> None:
    """
    Write two CSV files:
    - matched_offers.csv: all non-rejected offers (score >= 40, lane != Reject)
    - top_matches.csv: strong matches only (score >= SCORE_BAND_A or lane == A-core)
    Sorted by match_score descending.
    """
    scored = sorted(offers, key=lambda o: o.match_score, reverse=True)

    matched = [o for o in scored if o.matched_lane != "Reject" and o.match_score >= 40]
    top = [
        o for o in scored if o.match_score >= SCORE_BAND_A or o.matched_lane == "A-core"
    ]

    write_csv(matched, OUTPUT_MATCHED)
    write_csv(top, OUTPUT_TOP)

    logger.info(
        "Export complete — matched: %d, top: %d, rejected/ignored: %d",
        len(matched),
        len(top),
        len(offers) - len(matched),
    )
