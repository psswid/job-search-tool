# job_search/discovery/adapters/base.py
"""Base adapter interface for job board scrapers."""

from abc import ABC, abstractmethod
from job_search.discovery.schema import JobOffer


class BaseAdapter(ABC):
    """
    Each adapter scrapes one job board and returns a list of partially
    populated JobOffer objects. The scoring engine fills the remaining fields.
    """

    source_name: str = ""

    @abstractmethod
    def fetch(self) -> list[JobOffer]:
        """Scrape the job board and return raw (unscored) JobOffer list."""
        ...
