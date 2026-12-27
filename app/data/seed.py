"""Synthetic legacy CRM seed data. Every flaw is intentional and labelled,
the way real customer data fails: duplicates, opt-outs, invalid phones,
free-text statuses/dates, orphan records, uncertain identities.
"""

from __future__ import annotations

LEGACY_LEADS = [
    # Aarav: same person, 3 rows, 3 phone formats, 3 statuses.
    (
        1,
        "Aarav Mehta",
        "+91 98765 43210",
        "aarav@example.com",
        "Skyline Heights",
        "New",
        "1.2 Cr",
        "yes",
        "no",
        "portal",
        "2026-11-02",
    ),
    (
        2,
        "Aarav Mehta",
        "09876543210",
        "",
        "Skyline Heights",
        "QUALIFIED",
        "Rs 1,20,00,000",
        "yes",
        "no",
        "ads",
        "2026-11-20",
    ),
    (
        3,
        "A. Mehta",
        "98765-43210",
        "aarav@example.com",
        "Palm Enclave",
        "contacted",
        "1.1cr",
        "",
        "no",
        "walk-in",
        "2026-12-01",
    ),
    # Sana: opted out in one row, 'hot' in another. Opt-out must win.
    (
        4,
        "Sana Khan",
        "9812345678",
        "sana@example.com",
        "Skyline Heights",
        "hot",
        "85L",
        "yes",
        "no",
        "portal",
        "2026-11-05",
    ),
    (
        5,
        "Sana Khan",
        "+919812345678",
        "",
        "Skyline Heights",
        "contacted",
        "85 lakh",
        "STOP",
        "no",
        "ads",
        "2026-12-10",
    ),
    # Rohan: already received the Qualified message. Never send it again.
    (
        6,
        "Rohan Sharma",
        "9900112233",
        "rohan@example.com",
        "Palm Enclave",
        "qualified",
        "95L",
        "opted in",
        "yes",
        "referral",
        "2026-10-15",
    ),
    # Priya: two rows, same name + same last-4 digits, different phones.
    # Could be one person with a new number, or two different Priyas.
    # A human must decide — auto-merging strangers is worse than a duplicate.
    (
        7,
        "Priya Nair",
        "9742001122",
        "",
        "Lakeview Residences",
        "new",
        "70L",
        "yes",
        "no",
        "portal",
        "2026-12-03",
    ),
    (
        8,
        "Priya Nair",
        "9886001122",
        "",
        "Lakeview Residences",
        "contacted",
        "72L",
        "yes",
        "no",
        "ads",
        "2026-12-09",
    ),
    # Kabir: invalid phone — cannot be messaged, cannot be trusted. Quarantine.
    (
        9,
        "Kabir Singh",
        "12345",
        "kabir@example.com",
        "Skyline Heights",
        "new",
        "60L",
        "yes",
        "no",
        "portal",
        "2026-12-11",
    ),
    # Meera: consent blank. Unknown is not permission.
    (
        10,
        "Meera Joshi",
        "9632587410",
        "meera@example.com",
        "Lakeview Residences",
        "new",
        "1.5 Cr",
        "",
        "no",
        "walk-in",
        "2026-12-12",
    ),
    # Vikram: clean single row, the control case.
    (
        11,
        "Vikram Rao",
        "9008007006",
        "vikram@example.com",
        "Palm Enclave",
        "contacted",
        "2 Cr",
        "yes",
        "no",
        "referral",
        "2026-12-13",
    ),
    # Ananya: garbage status + garbage budget.
    (
        12,
        "Ananya Iyer",
        "9111222333",
        "ananya@example.com",
        "Skyline Heights",
        "???",
        "flexible",
        "yes",
        "no",
        "ads",
        "2026-12-14",
    ),
]

LEGACY_VISITS = [
    (1, 1, "Skyline Heights", "2026-12-20 11:00", "booked"),
    (2, 2, "Skyline Heights", "20/12/2026 11:00 AM", "confirmed"),  # same visit, dup
    (3, 6, "Palm Enclave", "2026-12-18 16:00", "done"),
    (4, 999, "Skyline Heights", "2026-12-21 10:00", "booked"),  # orphan lead
    (5, 11, "Palm Enclave", "next Sunday maybe", "booked"),  # unparseable date
    (6, 4, "Skyline Heights", "2026-12-19 12:00", "no show"),
]

LEGACY_INTERACTIONS = [
    (1, 1, "call", "Asked for 3BHK price list", "2026-11-03"),
    (2, 2, "whatsapp", "Shared brochure PDF", "2026-11-21"),
    (3, 6, "call", "Qualified: budget + timeline confirmed", "2026-10-16"),
    (4, 777, "call", "Note for a lead that does not exist", "2026-11-01"),
]
