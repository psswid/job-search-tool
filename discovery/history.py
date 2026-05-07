# job_search/discovery/history.py
import json
import logging
from pathlib import Path

logger = logging.getLogger("discovery")


def load_seen(path: str) -> set[str]:
    """Load set of previously seen offer URLs from JSON file. Returns empty set if file missing."""
    p = Path(path)
    if not p.exists():
        logger.debug("No seen-history file at %s — starting fresh", path)
        return set()
    try:
        with p.open("r", encoding="utf-8") as f:
            data = json.load(f)
        return set(data.get("seen_urls", []))
    except (json.JSONDecodeError, KeyError) as e:
        logger.warning(
            "Could not parse seen-history file %s: %s — starting fresh", path, e
        )
        return set()


def save_seen(seen: set[str], path: str) -> None:
    """Persist the seen URL set to JSON file."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8") as f:
        json.dump({"seen_urls": sorted(seen)}, f, ensure_ascii=False, indent=2)
    logger.debug("Saved %d seen URLs to %s", len(seen), path)


def is_seen(url: str, seen: set[str]) -> bool:
    return url in seen


def mark_seen(url: str, seen: set[str]) -> None:
    seen.add(url)
