# job_search/discovery/adapters/_salary.py
"""
Salary string parser: extracts min/max numeric values from raw Polish salary strings.

Examples handled:
  "22 000 – 26 000 PLN net/month (B2B)"
  "20000-25000 PLN"
  "od 18 000 PLN"
  "do 24 000 PLN"
  "130–140 PLN/hour"
  "130–140 zł netto (+ VAT) / godz."
  "Undisclosed"
  ""
"""

import re
from typing import Optional

# Strip common non-numeric separators in PLN amounts (space, thin-space, nbsp)
_CLEAN = re.compile(r"[\s\u00a0\u202f]+")

# Hourly markers — checked before monthly default
_HOURLY_RE = re.compile(r"(/h(?:r|our)?\b|godz\.?|na\s+godzin)", re.I)


def _strip_number(text: str) -> Optional[int]:
    """Extract first integer from a string fragment.

    Handles plain integers and 'k' shorthand (e.g. '23.5k' → 23500).
    """
    cleaned = _CLEAN.sub("", text)
    # Handle decimal-k notation: 23.5k or 23k
    k_match = re.search(r"(\d+(?:\.\d+)?)[kK]", cleaned)
    if k_match:
        return int(float(k_match.group(1)) * 1000)
    m = re.search(r"\d+", cleaned)
    if m:
        return int(m.group())
    return None


def parse_salary(raw: str) -> tuple[Optional[int], Optional[int], str]:
    """
    Parse a raw salary string.

    Returns:
        (salary_min, salary_max, salary_unit)
        salary_unit is always "month" for PLN strings, "" for undisclosed.
    """
    if not raw:
        return None, None, ""

    text = raw.strip()

    # Unit detection — hourly takes precedence over monthly
    if _HOURLY_RE.search(text):
        unit = "hour"
    elif re.search(r"(PLN|zł|brutto|netto|net|b2b|uop)", text, re.I):
        unit = "month"
    else:
        unit = ""

    # Range: "22 000 – 26 000" or "22000-26000" or "23.5k–28.6k"
    range_match = re.search(
        r"(\d[\d\s\u00a0\u202f]*(?:\.\d+)?[kK]?|\d{4,})\s*[–—\-]\s*(\d[\d\s\u00a0\u202f]*(?:\.\d+)?[kK]?|\d{4,})",
        text,
    )
    if range_match:
        lo = _strip_number(range_match.group(1))
        hi = _strip_number(range_match.group(2))
        if lo and hi:
            return lo, hi, unit or "month"

    # "od X" — from X
    od_match = re.search(r"\bod\b\s*([\d\s\u00a0\u202f]+)", text, re.I)
    if od_match:
        val = _strip_number(od_match.group(1))
        if val:
            return val, None, unit or "month"

    # "do X" — up to X
    do_match = re.search(r"\bdo\b\s*([\d\s\u00a0\u202f]+)", text, re.I)
    if do_match:
        val = _strip_number(do_match.group(1))
        if val:
            return None, val, unit or "month"

    # Single number
    single = re.search(r"(\d[\d\s\u00a0\u202f]{3,})", text)
    if single:
        val = _strip_number(single.group(1))
        if val:
            return val, val, unit or "month"

    return None, None, ""
