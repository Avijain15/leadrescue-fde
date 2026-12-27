"""Phase 2 — MIGRATE + RECONCILE.

Builds the clean model from the legacy CRM and proves every legacy record
is accounted for: migrated, merged as a duplicate, or quarantined with a
reason. Safe to re-run: clean tables rebuild deterministically while human
review decisions and Qualified-message history survive.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from app.config import DEFAULT_DB_PATH
from app.data.audit import find_uncertain_pairs
from app.data.normalize import (
    STATUS_PRIORITY,
    VISIT_STATUS_MAP,
    normalize_consent,
    normalize_phone,
    normalize_status,
    parse_budget_inr,
    parse_visit_datetime,
    slugify,
)
from app.data.store import audit, connect, init_db, now


def run_migration(db_path: str | Path = DEFAULT_DB_PATH) -> dict[str, Any]:
    init_db(db_path)
    with connect(db_path) as conn:
        legacy_leads = [dict(r) for r in conn.execute("SELECT * FROM legacy_leads")]
        legacy_visits = [
            dict(r) for r in conn.execute("SELECT * FROM legacy_site_visits")
        ]
        legacy_interactions = [
            dict(r) for r in conn.execute("SELECT * FROM legacy_interactions")
        ]
        decisions = {
            r["pair_key"]: r["decision"]
            for r in conn.execute("SELECT * FROM review_decisions")
        }
        # Qualified messages already sent through this system must survive
        # a re-migration, or we would break the exactly-once promise.
        sent_qualified_phones = {
            r["phone_e164"]
            for r in conn.execute(
                "SELECT phone_e164 FROM message_log WHERE template='qualified_lead'"
            )
        }

        # Union-find: group legacy rows into people. Exact phone = same
        # person. Human-approved uncertain pairs also union. Nothing else does.
        parent: dict[int, int] = {}

        def find(x: int) -> int:
            parent.setdefault(x, x)
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(a: int, b: int) -> None:
            parent[find(a)] = find(b)

        quarantined_leads: list[tuple[dict, str]] = []
        by_phone: dict[str, list[dict]] = defaultdict(list)
        for lead in legacy_leads:
            phone = normalize_phone(lead["phone"])
            if phone is None:
                quarantined_leads.append(
                    (lead, f"Invalid phone '{lead['phone']}' cannot be trusted")
                )
            else:
                lead["_phone"] = phone
                by_phone[phone].append(lead)
                find(lead["legacy_id"])
        for rows in by_phone.values():
            for row in rows[1:]:
                union(rows[0]["legacy_id"], row["legacy_id"])

        uncertain = find_uncertain_pairs(legacy_leads)
        for pair in uncertain:
            if decisions.get(pair["pair_key"]) == "merged":
                union(pair["legacy_ids"][0], pair["legacy_ids"][1])

        groups: dict[int, list[dict]] = defaultdict(list)
        for rows in by_phone.values():
            for row in rows:
                groups[find(row["legacy_id"])].append(row)

        # Rebuild clean tables from scratch (deterministic, re-runnable).
        for table in (
            "lead_projects",
            "site_visits",
            "interactions",
            "quarantine",
            "merge_review",
            "leads",
            "projects",
        ):
            conn.execute(f"DELETE FROM {table}")

        legacy_to_clean: dict[int, str] = {}
        merged_extra_rows = 0
        for rows in groups.values():
            rows.sort(key=lambda r: r["legacy_id"])
            merged_extra_rows += len(rows) - 1
            phones = sorted({r["_phone"] for r in rows})
            canonical_phone = phones[0]
            lead_id = "LEAD-" + canonical_phone[-10:]
            # Longest name is usually the fullest ('Aarav Mehta' > 'A. Mehta').
            full_name = max((r["full_name"] for r in rows), key=len)
            email = next((r["email"] for r in rows if r["email"]), None)
            statuses = [normalize_status(r["status"]) for r in rows]
            statuses = [s for s in statuses if s]
            status = (
                max(statuses, key=lambda s: STATUS_PRIORITY[s]) if statuses else "new"
            )
            consents = [normalize_consent(r["consent"]) for r in rows]
            # Safety rule: one STOP anywhere means opted out everywhere.
            consent = (
                "opted_out"
                if "opted_out" in consents
                else "opted_in"
                if "opted_in" in consents
                else "unknown"
            )
            budgets = [parse_budget_inr(r["budget"]) for r in rows]
            budgets = [b for b in budgets if b]
            qualified_sent = any(
                (r["qualified_msg_sent"] or "").lower() == "yes" for r in rows
            ) or bool(set(phones) & sent_qualified_phones)
            conn.execute(
                "INSERT INTO leads (id, full_name, phone_e164, email, status,"
                " budget_inr, consent_status, source_row_count,"
                " qualified_message_sent_at, migrated_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    lead_id,
                    full_name,
                    canonical_phone,
                    email,
                    status,
                    max(budgets) if budgets else None,
                    consent,
                    len(rows),
                    "legacy-record" if qualified_sent else None,
                    now(),
                ),
            )
            for row in rows:
                legacy_to_clean[row["legacy_id"]] = lead_id
                project_id = slugify(row["project_name"])
                conn.execute(
                    "INSERT OR IGNORE INTO projects VALUES (?,?)",
                    (project_id, row["project_name"]),
                )
                conn.execute(
                    "INSERT OR IGNORE INTO lead_projects VALUES (?,?)",
                    (lead_id, project_id),
                )

        for lead, reason in quarantined_leads:
            conn.execute(
                "INSERT INTO quarantine (legacy_table, legacy_id, reason, payload)"
                " VALUES ('legacy_leads',?,?,?)",
                (
                    lead["legacy_id"],
                    reason,
                    json.dumps(
                        {k: v for k, v in lead.items() if not k.startswith("_")}
                    ),
                ),
            )

        for pair in uncertain:
            decision = decisions.get(pair["pair_key"])
            conn.execute(
                "INSERT INTO merge_review (pair_key, legacy_ids, reason, status)"
                " VALUES (?,?,?,?)",
                (
                    pair["pair_key"],
                    json.dumps(pair["legacy_ids"]),
                    pair["reason"],
                    decision or "pending",
                ),
            )

        # Site visits: map, dedupe identical visits, quarantine the rest.
        seen_visits: set[tuple] = set()
        clean_visits = dup_visits = quarantined_visits = 0
        for visit in legacy_visits:
            lead_id = legacy_to_clean.get(visit["legacy_lead_id"])
            when = parse_visit_datetime(visit["visit_when"])
            vstatus = VISIT_STATUS_MAP.get(
                (visit["visit_status"] or "").strip().lower()
            )
            reason = None
            if lead_id is None:
                reason = (
                    f"Orphan: legacy lead {visit['legacy_lead_id']} "
                    "does not exist or was quarantined"
                )
            elif when is None:
                reason = f"Unparseable visit date '{visit['visit_when']}'"
            elif vstatus is None:
                reason = f"Unknown visit status '{visit['visit_status']}'"
            if reason:
                quarantined_visits += 1
                conn.execute(
                    "INSERT INTO quarantine (legacy_table, legacy_id, reason, payload)"
                    " VALUES ('legacy_site_visits',?,?,?)",
                    (visit["legacy_id"], reason, json.dumps(visit)),
                )
                continue
            project_id = slugify(visit["project_name"])
            conn.execute(
                "INSERT OR IGNORE INTO projects VALUES (?,?)",
                (project_id, visit["project_name"]),
            )
            key = (lead_id, project_id, when)
            if key in seen_visits:
                dup_visits += 1
                continue
            seen_visits.add(key)
            conn.execute(
                "INSERT INTO site_visits (lead_id, project_id, scheduled_at,"
                " status, legacy_ref) VALUES (?,?,?,?,?)",
                (
                    lead_id,
                    project_id,
                    when,
                    vstatus,
                    f"legacy-visit-{visit['legacy_id']}",
                ),
            )
            clean_visits += 1

        clean_interactions = quarantined_interactions = 0
        for item in legacy_interactions:
            lead_id = legacy_to_clean.get(item["legacy_lead_id"])
            if lead_id is None:
                quarantined_interactions += 1
                conn.execute(
                    "INSERT INTO quarantine (legacy_table, legacy_id, reason, payload)"
                    " VALUES ('legacy_interactions',?,?,?)",
                    (
                        item["legacy_id"],
                        f"Orphan: legacy lead {item['legacy_lead_id']} does not exist",
                        json.dumps(item),
                    ),
                )
                continue
            conn.execute(
                "INSERT INTO interactions (lead_id, channel, summary, legacy_ref)"
                " VALUES (?,?,?,?)",
                (
                    lead_id,
                    item["channel"],
                    item["summary"],
                    f"legacy-interaction-{item['legacy_id']}",
                ),
            )
            clean_interactions += 1

        clean_leads = conn.execute("SELECT COUNT(*) FROM leads").fetchone()[0]
        reconciliation = {
            "legacy_leads": len(legacy_leads),
            "clean_leads": clean_leads,
            "merged_duplicate_rows": merged_extra_rows,
            "quarantined_leads": len(quarantined_leads),
            "leads_accounted_for": clean_leads
            + merged_extra_rows
            + len(quarantined_leads),
            "legacy_site_visits": len(legacy_visits),
            "clean_site_visits": clean_visits,
            "duplicate_visits_removed": dup_visits,
            "quarantined_visits": quarantined_visits,
            "visits_accounted_for": clean_visits + dup_visits + quarantined_visits,
            "legacy_interactions": len(legacy_interactions),
            "clean_interactions": clean_interactions,
            "quarantined_interactions": quarantined_interactions,
            "pending_merge_reviews": sum(
                1 for p in uncertain if p["pair_key"] not in decisions
            ),
        }
        reconciliation["fully_reconciled"] = (
            reconciliation["leads_accounted_for"] == len(legacy_leads)
            and reconciliation["visits_accounted_for"] == len(legacy_visits)
            and clean_interactions + quarantined_interactions
            == len(legacy_interactions)
        )
        conn.execute(
            "INSERT INTO migration_runs (ran_at, reconciliation) VALUES (?,?)",
            (now(), json.dumps(reconciliation)),
        )
        audit(conn, "migration_run", reconciliation)
        return reconciliation
