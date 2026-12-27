"""Normalisation helpers — the unglamorous heart of FDE data work.

Legacy systems store the same fact many ways. These pure functions turn
messy values into canonical ones, or return None/unknown when a value
cannot be trusted. They never guess permission or identity.
"""

from __future__ import annotations

import re
from datetime import datetime


def normalize_phone(raw: str | None) -> str | None:
    """Return +91XXXXXXXXXX or None if the number cannot be trusted.

    Legacy reality: '+91 98765 43210', '09876543210', '98765-43210' and
    '12345' all sit in the same column. Identity resolution starts here:
    two rows are the same person only if they normalise to the same phone.
    """
    if not raw:
        return None
    digits = re.sub(r"\D", "", str(raw))
    if digits.startswith("91") and len(digits) == 12:
        digits = digits[2:]
    elif digits.startswith("0") and len(digits) == 11:
        digits = digits[1:]
    if len(digits) == 10 and digits[0] in "6789":
        return "+91" + digits
    return None


STATUS_MAP = {
    "new": "new",
    "fresh": "new",
    "untouched": "new",
    "contacted": "contacted",
    "called": "contacted",
    "in discussion": "contacted",
    "qualified": "qualified",
    "qualifed": "qualified",
    "hot": "qualified",
    "visit scheduled": "visit_scheduled",
    "sv booked": "visit_scheduled",
    "visit done": "visit_done",
    "sv done": "visit_done",
    "lost": "lost",
    "not interested": "lost",
    "junk": "lost",
}
# When duplicate rows disagree, the furthest-along status wins — except that
# an opt-out always wins over everything (safety beats sales progress).
STATUS_PRIORITY = {
    "new": 1,
    "contacted": 2,
    "qualified": 3,
    "visit_scheduled": 4,
    "visit_done": 5,
    "lost": 0,
}


def normalize_status(raw: str | None) -> str | None:
    return STATUS_MAP.get((raw or "").strip().lower())


def normalize_consent(raw: str | None) -> str:
    value = (raw or "").strip().lower()
    if value in {"yes", "y", "opted in", "opt-in", "true"}:
        return "opted_in"
    if value in {"no", "n", "stop", "opted out", "opt-out", "unsubscribed"}:
        return "opted_out"
    return "unknown"  # blank/garbage: we do NOT assume permission


def parse_budget_inr(raw: str | None) -> int | None:
    """'1.2 Cr' -> 12000000, '85L' -> 8500000, 'Rs 90,00,000' -> 9000000."""
    if not raw:
        return None
    text = str(raw).lower().replace(",", "").replace("₹", "").replace("rs", "").strip()
    match = re.search(r"([\d.]+)\s*(cr|crore|l|lakh|lac)?", text)
    if not match:
        return None
    amount = float(match.group(1))
    unit = match.group(2)
    if unit in {"cr", "crore"}:
        amount *= 10_000_000
    elif unit in {"l", "lakh", "lac"}:
        amount *= 100_000
    return int(amount)


def parse_visit_datetime(raw: str | None) -> str | None:
    if not raw:
        return None
    for fmt in ("%Y-%m-%d %H:%M", "%d/%m/%Y %I:%M %p", "%d-%b-%Y %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(raw).strip(), fmt).isoformat(
                timespec="minutes"
            )
        except ValueError:
            continue
    return None


VISIT_STATUS_MAP = {
    "scheduled": "scheduled",
    "booked": "scheduled",
    "confirmed": "scheduled",
    "done": "completed",
    "completed": "completed",
    "visited": "completed",
    "no show": "no_show",
    "noshow": "no_show",
    "cancelled": "cancelled",
}


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.strip().lower()).strip("-")
