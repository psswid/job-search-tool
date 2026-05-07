# job_search/discovery/schema.py
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class JobOffer:
    # Source metadata
    source: str  # "justjoin" | "nofluffjobs"
    scraped_at: str  # ISO 8601 datetime string

    # Offer identity
    company: str
    title: str
    url: str

    # Location and work model
    location: str  # city or "Remote"
    remote_mode: str  # "remote" | "hybrid" | "office" | "unknown"

    # Contract
    employment_type: str  # "b2b" | "uop" | "both" | "unknown"

    # Salary
    salary_raw: str  # original salary string, unparsed
    salary_min: Optional[int] = None  # parsed monthly PLN minimum
    salary_max: Optional[int] = None  # parsed monthly PLN maximum
    salary_unit: str = "unknown"  # "month" | "hour" | "unknown"

    # Role characteristics
    seniority: str = "unknown"  # "junior" | "mid" | "senior" | "unknown"
    technologies: list[str] = field(default_factory=list)  # lowercase list

    # Scoring output (populated by engine)
    matched_lane: str = (
        "unscored"  # "A-core" | "B-expand" | "C-selective" | "Reject" | "unscored"
    )
    match_score: int = 0  # 0–100
    match_reasons: list[str] = field(default_factory=list)
    rejection_flags: list[str] = field(default_factory=list)

    # History
    is_seen_before: bool = False
