"""End-to-end tests: each test is one promise the FDE makes to the customer."""

import pytest
from fastapi.testclient import TestClient

from app.data.audit import run_audit
from app.data.migration import run_migration
from app.data.store import connect, init_db
from app.domain.policy import decide
from app.main import create_app


@pytest.fixture()
def db(tmp_path):
    path = tmp_path / "leadrescue.db"
    init_db(path, reset=True)
    return path


@pytest.fixture()
def client(db):
    return TestClient(create_app(db))


def test_audit_measures_the_mess_without_changing_it(db):
    report = run_audit(db)
    assert report["legacy_leads"] == 12
    assert report["duplicate_phone_groups"] == 2  # Aarav + Sana
    assert report["duplicate_extra_rows"] == 3
    assert report["invalid_phones"] == 1  # Kabir '12345'
    assert report["consent_opted_out_rows"] == 1  # Sana STOP
    assert report["already_sent_qualified_rows"] == 1  # Rohan
    assert report["uncertain_identity_pairs"] == 1  # the two Priyas
    assert report["orphan_visits"] == 1
    assert report["unparseable_visit_dates"] == 1
    with connect(db) as conn:  # audit changed nothing
        assert conn.execute("SELECT COUNT(*) FROM leads").fetchone()[0] == 0


def test_migration_reconciles_every_record(db):
    rec = run_migration(db)
    assert rec["fully_reconciled"] is True
    assert rec["legacy_leads"] == 12
    assert rec["clean_leads"] == 8
    assert rec["merged_duplicate_rows"] == 3
    assert rec["quarantined_leads"] == 1
    assert rec["leads_accounted_for"] == 12
    assert rec["clean_site_visits"] == 3
    assert rec["duplicate_visits_removed"] == 1
    assert rec["quarantined_visits"] == 2
    assert rec["pending_merge_reviews"] == 1


def test_opt_out_wins_and_qualified_history_survives(db):
    run_migration(db)
    with connect(db) as conn:
        sana = conn.execute(
            "SELECT * FROM leads WHERE phone_e164='+919812345678'"
        ).fetchone()
        rohan = conn.execute(
            "SELECT * FROM leads WHERE phone_e164='+919900112233'"
        ).fetchone()
        aarav = conn.execute(
            "SELECT * FROM leads WHERE phone_e164='+919876543210'"
        ).fetchone()
    assert sana["consent_status"] == "opted_out"  # STOP beats 'hot'
    assert rohan["qualified_message_sent_at"]  # already sent in legacy
    assert aarav["source_row_count"] == 3  # 3 rows -> 1 person
    assert aarav["status"] == "qualified"  # furthest status wins
    assert aarav["budget_inr"] == 12_000_000  # '1.2 Cr' parsed


def test_migration_is_safe_to_rerun(db):
    first = run_migration(db)
    second = run_migration(db)
    assert first["clean_leads"] == second["clean_leads"] == 8
    assert second["fully_reconciled"] is True


def test_uncertain_merge_waits_for_human_then_persists(client, db):
    run_migration(db)
    with connect(db) as conn:
        review = conn.execute("SELECT * FROM merge_review").fetchone()
        priyas = conn.execute(
            "SELECT COUNT(*) FROM leads WHERE full_name='Priya Nair'"
        ).fetchone()[0]
    assert review["status"] == "pending"
    assert priyas == 2  # not auto-merged: could be two different people

    res = client.post(
        f"/api/review/{review['id']}/decision",
        json={"decision": "merged", "decided_by": "akshat"},
    )
    assert res.status_code == 200
    with connect(db) as conn:
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM leads WHERE full_name='Priya Nair'"
            ).fetchone()[0]
            == 1
        )
    run_migration(db)  # human decision survives re-migration
    with connect(db) as conn:
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM leads WHERE full_name='Priya Nair'"
            ).fetchone()[0]
            == 1
        )


def test_policy_guard_decisions():
    opted_out = {"consent_status": "opted_out", "qualified_message_sent_at": None}
    unknown = {"consent_status": "unknown", "qualified_message_sent_at": None}
    already = {"consent_status": "opted_in", "qualified_message_sent_at": "x"}
    ok = {"consent_status": "opted_in", "qualified_message_sent_at": None}
    args = {"template": "qualified_lead"}
    assert decide("get_lead_360", {}, ok).action == "auto"
    assert decide("send_whatsapp_message", args, opted_out).action == "deny"
    assert decide("send_whatsapp_message", args, unknown).action == "deny"
    assert decide("send_whatsapp_message", args, already).action == "deny"
    assert decide("send_whatsapp_message", args, ok).action == "approval"
    assert decide("delete_everything", {}, ok).action == "deny"


def _run_agent(client, lead_id):
    res = client.post(
        "/api/agent/run",
        json={
            "lead_id": lead_id,
            "intent": "qualify_and_book",
            "project_id": "skyline-heights",
            "visit_at": "2026-12-28 11:00",
        },
    )
    assert res.status_code == 200, res.text
    return res.json()


def test_agent_proposes_but_nothing_sends_before_approval(client, db):
    run_migration(db)
    out = _run_agent(client, "LEAD-9876543210")  # Aarav
    assert out["status"] == "waiting_approval"
    assert len(out["approval_ids"]) == 2  # message + visit (already qualified)
    with connect(db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM message_log").fetchone()[0] == 0


def test_approval_executes_exactly_once_and_role_is_enforced(client, db):
    run_migration(db)
    _run_agent(client, "LEAD-9876543210")
    state = client.get("/api/state").json()
    msg_approval = next(
        a for a in state["approvals"] if a["tool_name"] == "send_whatsapp_message"
    )
    # An RM cannot approve an outbound Qualified message.
    res = client.post(
        f"/api/approvals/{msg_approval['id']}/approve",
        json={"actor_role": "rm", "decided_by": "rm1"},
    )
    assert res.status_code == 403
    # Sales manager can; approving twice still sends exactly once.
    for _ in range(2):
        res = client.post(
            f"/api/approvals/{msg_approval['id']}/approve",
            json={"actor_role": "sales_manager", "decided_by": "akshat"},
        )
        assert res.status_code == 200
    with connect(db) as conn:
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM message_log WHERE template='qualified_lead'"
            ).fetchone()[0]
            == 1
        )
    # A second agent run must not even propose resending Qualified.
    out2 = _run_agent(client, "LEAD-9876543210")
    assert any("already sent" in b["reason"] for b in out2["blocked"])


def test_opted_out_and_unknown_consent_are_blocked_by_code(client, db):
    run_migration(db)
    sana = _run_agent(client, "LEAD-9812345678")
    assert sana["status"] == "blocked_by_policy"
    assert sana["approval_ids"] == []
    assert any("opted out" in b["reason"].lower() for b in sana["blocked"])
    meera = _run_agent(client, "LEAD-9632587410")
    assert any("unknown" in b["reason"].lower() for b in meera["blocked"])
    with connect(db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM message_log").fetchone()[0] == 0
        # Blocked runs still leave an internal note for the human RM.
        assert conn.execute("SELECT COUNT(*) FROM internal_notes").fetchone()[0] >= 1


def test_rohan_never_gets_a_second_qualified_message(client, db):
    run_migration(db)
    out = _run_agent(client, "LEAD-9900112233")
    assert any("already sent" in b["reason"] for b in out["blocked"])
    state = client.get("/api/state").json()
    assert not any(
        a["tool_name"] == "send_whatsapp_message" for a in state["approvals"]
    )


def test_reset_restores_the_legacy_mess(client, db):
    run_migration(db)
    res = client.post("/api/reset")
    assert res.status_code == 200
    state = client.get("/api/state").json()
    assert len(state["legacy_leads"]) == 12
    assert state["leads"] == []
    assert state["metrics"]["messages_sent"] == 0


def test_mcp_tools_are_discoverable(client, db):
    run_migration(db)
    tools = client.get("/api/tools").json()["tools"]
    names = {t["name"] for t in tools}
    assert {
        "get_lead_360",
        "check_consent",
        "send_whatsapp_message",
        "schedule_site_visit",
        "update_lead_status",
        "add_internal_note",
        "list_projects",
    } <= names
