"""Phase 1 — AUDIT: measure the flaws in the legacy CRM, change nothing."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

from app.config import DEFAULT_DB_PATH
from app.data.normalize import (
    normalize_consent,
    normalize_phone,
    normalize_status,
    parse_visit_datetime,
)
from app.data.store import audit, connect, init_db


def run_audit(db_path: str | Path = DEFAULT_DB_PATH) -> dict[str, Any]:
    init_db(db_path)
    with connect(db_path) as conn:
        leads = [dict(r) for r in conn.execute("SELECT * FROM legacy_leads")]
        visits = [dict(r) for r in conn.execute("SELECT * FROM legacy_site_visits")]
        interactions = [
            dict(r) for r in conn.execute("SELECT * FROM legacy_interactions")
        ]

    phones = [normalize_phone(lead["phone"]) for lead in leads]
    valid = [p for p in phones if p]
    dup_groups = {p: c for p, c in Counter(valid).items() if c > 1}
    lead_ids = {lead["legacy_id"] for lead in leads}
    uncertain = find_uncertain_pairs(leads)

    report = {
        "legacy_leads": len(leads),
        "duplicate_phone_groups": len(dup_groups),
        "duplicate_extra_rows": sum(c - 1 for c in dup_groups.values()),
        "invalid_phones": sum(1 for p in phones if not p),
        "unknown_statuses": sum(
            1 for lead in leads if normalize_status(lead["status"]) is None
        ),
        "consent_unknown": sum(
            1 for lead in leads if normalize_consent(lead["consent"]) == "unknown"
        ),
        "consent_opted_out_rows": sum(
            1 for lead in leads if normalize_consent(lead["consent"]) == "opted_out"
        ),
        "already_sent_qualified_rows": sum(
            1 for lead in leads if (lead["qualified_msg_sent"] or "").lower() == "yes"
        ),
        "uncertain_identity_pairs": len(uncertain),
        "legacy_site_visits": len(visits),
        "orphan_visits": sum(1 for v in visits if v["legacy_lead_id"] not in lead_ids),
        "unparseable_visit_dates": sum(
            1 for v in visits if parse_visit_datetime(v["visit_when"]) is None
        ),
        "orphan_interactions": sum(
            1 for i in interactions if i["legacy_lead_id"] not in lead_ids
        ),
    }
    with connect(db_path) as conn:
        audit(conn, "audit_run", report)
    return report


def find_uncertain_pairs(leads: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Same name + same phone last-4, different full phone = maybe-same-person.

    Exact phone match = safe to auto-merge. This pattern = human review.
    Knowing where automation must stop is a core FDE judgement.
    """
    pairs = []
    valid = [(lead, normalize_phone(lead["phone"])) for lead in leads]
    valid = [(lead, p) for lead, p in valid if p]
    for i in range(len(valid)):
        for j in range(i + 1, len(valid)):
            (a, pa), (b, pb) = valid[i], valid[j]
            if pa == pb:
                continue
            same_name = a["full_name"].strip().lower() == b["full_name"].strip().lower()
            if same_name and pa[-4:] == pb[-4:]:
                ids = sorted([a["legacy_id"], b["legacy_id"]])
                pairs.append(
                    {
                        "pair_key": f"{ids[0]}-{ids[1]}",
                        "legacy_ids": ids,
                        "reason": (
                            f"Same name '{a['full_name']}' and same phone "
                            f"last-4 ({pa[-4:]}), different full numbers "
                            f"{pa} vs {pb}"
                        ),
                    }
                )
    return pairs
