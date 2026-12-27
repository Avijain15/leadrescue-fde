"""MCP server over the CLEAN data model — the agent's only doorway.

ELI5: The agent never touches the legacy junk drawer, and never writes SQL.
It gets a small menu of tools over trusted data. Each tool re-checks the
safety rules itself (defense in depth): even if some other caller bypassed
the policy guard, send_whatsapp_message still refuses an opted-out lead and
still refuses a second Qualified message.
"""

from __future__ import annotations

import os
from typing import Any

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from app.config import DEFAULT_DB_PATH
from app.data.store import connect, init_db, now

DB_PATH = os.environ.get("LEADRESCUE_DB_PATH", str(DEFAULT_DB_PATH))

mcp = MCPServer(
    "leadrescue-clean-crm",
    instructions=(
        "Trusted real-estate CRM. Always get_lead_360 and check_consent "
        "before proposing any outbound message."
    ),
)


def _lead_or_error(conn, lead_id: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
    if not row:
        raise ToolError(
            f"No clean lead {lead_id}. Has the migration run? "
            "The agent only sees migrated, trusted data."
        )
    return dict(row)


@mcp.tool()
def list_projects() -> dict[str, Any]:
    """List real-estate projects in the clean CRM. Read-only."""
    init_db(DB_PATH)
    with connect(DB_PATH) as conn:
        rows = conn.execute("SELECT * FROM projects ORDER BY name").fetchall()
        return {"projects": [dict(r) for r in rows]}


@mcp.tool()
def get_lead_360(lead_id: str) -> dict[str, Any]:
    """Full trusted view of one lead: profile, projects, visits, history. Read-only."""
    init_db(DB_PATH)
    with connect(DB_PATH) as conn:
        lead = _lead_or_error(conn, lead_id)
        lead["projects"] = [
            dict(r)
            for r in conn.execute(
                "SELECT p.id, p.name FROM lead_projects lp JOIN projects p"
                " ON p.id = lp.project_id WHERE lp.lead_id = ?",
                (lead_id,),
            )
        ]
        lead["site_visits"] = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM site_visits WHERE lead_id = ? ORDER BY scheduled_at",
                (lead_id,),
            )
        ]
        lead["interactions"] = [
            dict(r)
            for r in conn.execute(
                "SELECT channel, summary FROM interactions WHERE lead_id = ?",
                (lead_id,),
            )
        ]
        lead["messages_sent"] = [
            dict(r)
            for r in conn.execute(
                "SELECT template, body, created_at FROM message_log"
                " WHERE phone_e164 = ?",
                (lead["phone_e164"],),
            )
        ]
        return lead


@mcp.tool()
def check_consent(lead_id: str) -> dict[str, Any]:
    """Check whether this lead may be messaged. Read-only. Call before any send."""
    init_db(DB_PATH)
    with connect(DB_PATH) as conn:
        lead = _lead_or_error(conn, lead_id)
        return {
            "lead_id": lead_id,
            "consent_status": lead["consent_status"],
            "may_message": lead["consent_status"] == "opted_in",
            "qualified_message_already_sent": bool(lead["qualified_message_sent_at"]),
        }


@mcp.tool()
def send_whatsapp_message(
    lead_id: str, template: str, body: str, idempotency_key: str
) -> dict[str, Any]:
    """Send a WhatsApp message (lands in the outbox table in this project).

    Consequential. Enforces consent and the exactly-once Qualified rule in
    the tool itself, independent of the agent and the policy guard.
    """
    init_db(DB_PATH)
    with connect(DB_PATH) as conn:
        existing = conn.execute(
            "SELECT * FROM message_log WHERE idempotency_key = ?", (idempotency_key,)
        ).fetchone()
        if existing:
            return {**dict(existing), "already_existed": True}
        lead = _lead_or_error(conn, lead_id)
        if lead["consent_status"] == "opted_out":
            raise ToolError("Lead opted out (STOP). Sending is forbidden.")
        if lead["consent_status"] != "opted_in":
            raise ToolError("Consent unknown. Verify consent before messaging.")
        if template == "qualified_lead" and lead["qualified_message_sent_at"]:
            raise ToolError("Qualified Lead message already sent to this lead.")
        try:
            cur = conn.execute(
                "INSERT INTO message_log (lead_id, phone_e164, template, body,"
                " idempotency_key, created_at) VALUES (?,?,?,?,?,?)",
                (lead_id, lead["phone_e164"], template, body, idempotency_key, now()),
            )
        except Exception as exc:  # unique index = exactly-once backstop
            raise ToolError(f"Message blocked by database constraint: {exc}") from exc
        if template == "qualified_lead":
            conn.execute(
                "UPDATE leads SET qualified_message_sent_at = ? WHERE id = ?",
                (now(), lead_id),
            )
        row = conn.execute(
            "SELECT * FROM message_log WHERE id = ?", (cur.lastrowid,)
        ).fetchone()
        return {**dict(row), "already_existed": False}


@mcp.tool()
def schedule_site_visit(
    lead_id: str, project_id: str, scheduled_at: str, idempotency_key: str
) -> dict[str, Any]:
    """Book a site visit. A commitment to the customer — consequential."""
    init_db(DB_PATH)
    with connect(DB_PATH) as conn:
        existing = conn.execute(
            "SELECT * FROM site_visits WHERE idempotency_key = ?", (idempotency_key,)
        ).fetchone()
        if existing:
            return {**dict(existing), "already_existed": True}
        _lead_or_error(conn, lead_id)
        if not conn.execute(
            "SELECT 1 FROM projects WHERE id = ?", (project_id,)
        ).fetchone():
            raise ToolError(f"No project {project_id}")
        cur = conn.execute(
            "INSERT INTO site_visits (lead_id, project_id, scheduled_at, status,"
            " idempotency_key) VALUES (?,?,?,'scheduled',?)",
            (lead_id, project_id, scheduled_at, idempotency_key),
        )
        conn.execute(
            "UPDATE leads SET status = 'visit_scheduled' WHERE id = ?"
            " AND status IN ('new','contacted','qualified')",
            (lead_id,),
        )
        row = conn.execute(
            "SELECT * FROM site_visits WHERE id = ?", (cur.lastrowid,)
        ).fetchone()
        return {**dict(row), "already_existed": False}


@mcp.tool()
def update_lead_status(
    lead_id: str, new_status: str, idempotency_key: str
) -> dict[str, Any]:
    """Change pipeline status. Consequential: management reports depend on it."""
    init_db(DB_PATH)
    with connect(DB_PATH) as conn:
        lead = _lead_or_error(conn, lead_id)
        conn.execute("UPDATE leads SET status = ? WHERE id = ?", (new_status, lead_id))
        return {
            "lead_id": lead_id,
            "old_status": lead["status"],
            "new_status": new_status,
            "idempotency_key": idempotency_key,
        }


@mcp.tool()
def add_internal_note(lead_id: str, note: str, idempotency_key: str) -> dict[str, Any]:
    """Internal-only note. Low risk; the customer never sees it."""
    init_db(DB_PATH)
    with connect(DB_PATH) as conn:
        existing = conn.execute(
            "SELECT * FROM internal_notes WHERE idempotency_key = ?", (idempotency_key,)
        ).fetchone()
        if existing:
            return {**dict(existing), "already_existed": True}
        _lead_or_error(conn, lead_id)
        cur = conn.execute(
            "INSERT INTO internal_notes (lead_id, note, idempotency_key, created_at)"
            " VALUES (?,?,?,?)",
            (lead_id, note, idempotency_key, now()),
        )
        row = conn.execute(
            "SELECT * FROM internal_notes WHERE id = ?", (cur.lastrowid,)
        ).fetchone()
        return {**dict(row), "already_existed": False}


if __name__ == "__main__":
    init_db(DB_PATH)
    mcp.run(transport="stdio")
