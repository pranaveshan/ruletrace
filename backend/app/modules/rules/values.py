"""Parsing primitives shared by extraction and validation.

Keeping these in one module means the validator can independently re-derive a
parsed value from the raw evidence text and reject a correction that changes the
number without changing the quote.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation

MONTHS = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "sept": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}

AMOUNT_RE = re.compile(
    r"(?:Rs\.?|INR|₹)\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*(crore|lakh|lac|thousand)?",
    re.IGNORECASE,
)
DATE_RE = re.compile(
    r"\b(\d{1,2})(?:st|nd|rd|th)?\s+"
    r"(January|February|March|April|May|June|July|August|September|October|November|"
    r"December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\s+(\d{4})\b",
    re.IGNORECASE,
)
ISO_DATE_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")

EDUCATION_MAP = (
    (re.compile(r"\bclass\s*12\b|\b10\+2\b|\bhigher\s+secondary\b", re.IGNORECASE), "CLASS_12"),
    (re.compile(r"\bclass\s*10\b|\bmatriculation\b|\bhigh\s+school\b", re.IGNORECASE), "CLASS_10"),
    (re.compile(r"\bdiploma\b", re.IGNORECASE), "DIPLOMA"),
    (re.compile(r"\bpost[- ]?graduat\w*|\bmaster\w*\b", re.IGNORECASE), "POSTGRADUATE"),
    (re.compile(r"\bgraduat\w*|\bbachelor\w*|\bdegree\b", re.IGNORECASE), "UNDERGRADUATE"),
)


def parse_amount(number: str, suffix: str | None) -> int | None:
    try:
        amount = Decimal(number.replace(",", ""))
    except InvalidOperation:
        return None
    multiplier = {
        None: Decimal(1),
        "thousand": Decimal(1_000),
        "lakh": Decimal(100_000),
        "lac": Decimal(100_000),
        "crore": Decimal(10_000_000),
    }.get((suffix or "").lower(), Decimal(1))
    result = amount * multiplier
    if result != result.to_integral_value() or result <= 0:
        return None
    return int(result)


def find_date(text: str) -> tuple[str, str, int, int] | None:
    match = DATE_RE.search(text)
    if match:
        day = int(match.group(1))
        month = MONTHS[match.group(2).lower()]
        year = int(match.group(3))
        try:
            parsed = date(year, month, day)
        except ValueError:
            return None
        return match.group(0), parsed.isoformat(), match.start(), match.end()
    match = ISO_DATE_RE.search(text)
    if match:
        try:
            parsed = date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        except ValueError:
            return None
        return match.group(0), parsed.isoformat(), match.start(), match.end()
    return None


def education_matches(text: str) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for pattern, code in EDUCATION_MAP:
        match = pattern.search(text)
        if match and all(code != existing for existing, _ in found):
            found.append((code, match.group(0)))
    return found


def education_codes(text: str) -> list[str]:
    return [code for code, _ in education_matches(text)]
