"""Agent service: investigate, propose, wait for approval, execute once.

ELI5: The intern reads the file (auto), writes a proposal slip for
anything that touches the customer, and waits. The manager signs the
slip. Only then does the intern act — exactly as approved — and the
audit log records every step.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.agent.llm_planner import PlannerError, plan
from app.config import llm_settings
from app.data.store import audit, connect, init_db, now
from app.domain.policy import decide, role_can_approve
from app.mcp.client import call_mcp_tool


async def run_agent(
    db_path: str | Path,
    lead_id: str,
    intent: str,
    project_id: str | None = None,
    visit_at: str | None = None,
    planner_mode: str | None = None,
) -> dict[str, Any]:
    init_db(db_path)
    with connect(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO agent_runs (lead_id, intent, status, created_at)"
            " VALUES (?,?, 'running', ?)",
            (lead_id, intent, now()),
        )
        run_id = cur.lastrowid
        audit(
            conn,
            "run_started",
            {"lead_id": lead_id, "intent": intent, "planner_mode": planner_mode},
            run_id,
        )

    # Step 1: investigate through MCP read tools (auto-approved by policy).
    lead = await call_mcp_tool(db_path, "get_lead_360", {"lead_id": lead_id})
    consent = await call_mcp_tool(db_path, "check_consent", {"lead_id": lead_id})
    with connect(db_path) as conn:
        audit(
            conn,
            "investigated",
            {"lead": lead["full_name"], "status": lead["status"], "consent": consent},
            run_id,
        )

    # Step 2: plan (LLM or rules), then let the policy guard judge every
    # proposal. The planner only proposes; it can never execute or bypass
    # validation, policy, or human approval.
    mode = (planner_mode or llm_settings().default_planner or "auto").lower()
    try:
        result = await plan(lead, intent, project_id, visit_at, mode=mode)
    except PlannerError as exc:
        with connect(db_path) as conn:
            conn.execute(
                "UPDATE agent_runs SET status = 'planner_failed', summary = ?"
                " WHERE id = ?",
                (str(exc), run_id),
            )
            audit(conn, "planner_failed", {"error": str(exc)}, run_id)
        raise
    proposals = result.proposals
    planner_info = {
        "planner": result.planner,
        "provider": result.provider,
        "model": result.model,
        "reasoning": result.reasoning,
        "rejected_proposals": result.rejected,
        "fallback_reason": result.fallback_reason,
    }
    with connect(db_path) as conn:
        audit(conn, "planner_used", planner_info, run_id)
    approvals_created, blocked = [], []
    for proposal in proposals:
        decision = decide(proposal["tool_name"], proposal["arguments"], lead)
        if decision.action == "deny":
            blocked.append(
                {"tool_name": proposal["tool_name"], "reason": decision.reason}
            )
            with connect(db_path) as conn:
                audit(
                    conn,
                    "policy_denied",
                    {"tool": proposal["tool_name"], "reason": decision.reason},
                    run_id,
                )
            continue
        idempotency_key = f"run{run_id}-{proposal['tool_name']}"
        arguments = {**proposal["arguments"], "idempotency_key": idempotency_key}
        with connect(db_path) as conn:
            cur = conn.execute(
                "INSERT INTO approvals (run_id, tool_name, arguments,"
                " required_role, idempotency_key, created_at)"
                " VALUES (?,?,?,?,?,?)",
                (
                    run_id,
                    proposal["tool_name"],
                    json.dumps(arguments),
                    decision.required_role,
                    idempotency_key,
                    now(),
                ),
            )
            approval_id = cur.lastrowid
            audit(
                conn,
                "approval_requested",
                {
                    "approval_id": approval_id,
                    "tool": proposal["tool_name"],
                    "arguments": arguments,
                    "required_role": decision.required_role,
                },
                run_id,
            )
        approvals_created.append(approval_id)

    # If policy blocked everything, leave an internal note so a human RM
    # sees why the agent did nothing. Silence is also a failure mode.
    if blocked and not approvals_created:
        await call_mcp_tool(
            db_path,
            "add_internal_note",
            {
                "lead_id": lead_id,
                "note": "Agent blocked by policy: "
                + "; ".join(b["reason"] for b in blocked),
                "idempotency_key": f"run{run_id}-blocked-note",
            },
        )

    status = (
        "waiting_approval"
        if approvals_created
        else "blocked_by_policy"
        if blocked
        else "completed_no_action"
    )
    summary = (
        f"{len(approvals_created)} action(s) awaiting human approval; "
        f"{len(blocked)} blocked by policy."
    )
    with connect(db_path) as conn:
        conn.execute(
            "UPDATE agent_runs SET status = ?, summary = ? WHERE id = ?",
            (status, summary, run_id),
        )
        audit(conn, "run_planned", {"status": status, "summary": summary}, run_id)
    return {
        "run_id": run_id,
        "status": status,
        "summary": summary,
        "lead": {
            "id": lead["id"],
            "full_name": lead["full_name"],
            "status": lead["status"],
            "consent_status": lead["consent_status"],
        },
        "approval_ids": approvals_created,
        "blocked": blocked,
        "planner": planner_info,
    }


async def decide_approval(
    db_path: str | Path,
    approval_id: int,
    approve: bool,
    actor_role: str,
    decided_by: str,
) -> dict[str, Any]:
    """Approve -> execute the exact approved tool+arguments via MCP, once.

    Double-approving returns the original result; the idempotency key fixed
    at proposal time makes a second execution impossible.
    """
    init_db(db_path)
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM approvals WHERE id = ?", (approval_id,)
        ).fetchone()
        if not row:
            raise LookupError(f"No approval {approval_id}")
        approval = dict(row)
    if approval["status"] == "approved":
        return {
            "approval_id": approval_id,
            "status": "approved",
            "result": json.loads(approval["result"] or "{}"),
            "already_decided": True,
        }
    if approval["status"] == "rejected":
        return {
            "approval_id": approval_id,
            "status": "rejected",
            "already_decided": True,
        }
    if approve and not role_can_approve(actor_role, approval["required_role"]):
        raise PermissionError(
            f"This action needs role '{approval['required_role']}'; "
            f"you are acting as '{actor_role}'."
        )

    run_id = approval["run_id"]
    if not approve:
        with connect(db_path) as conn:
            conn.execute(
                "UPDATE approvals SET status='rejected', decided_by=? WHERE id=?",
                (decided_by, approval_id),
            )
            audit(
                conn,
                "approval_rejected",
                {
                    "approval_id": approval_id,
                    "tool": approval["tool_name"],
                    "decided_by": decided_by,
                },
                run_id,
            )
            _refresh_run_status(conn, run_id)
        return {"approval_id": approval_id, "status": "rejected"}

    arguments = json.loads(approval["arguments"])
    result = await call_mcp_tool(db_path, approval["tool_name"], arguments)
    with connect(db_path) as conn:
        conn.execute(
            "UPDATE approvals SET status='approved', decided_by=?, result=? WHERE id=?",
            (decided_by, json.dumps(result), approval_id),
        )
        audit(
            conn,
            "approval_executed",
            {
                "approval_id": approval_id,
                "tool": approval["tool_name"],
                "decided_by": decided_by,
                "result": result,
            },
            run_id,
        )
        _refresh_run_status(conn, run_id)
    return {"approval_id": approval_id, "status": "approved", "result": result}


def _refresh_run_status(conn, run_id: int) -> None:
    rows = conn.execute(
        "SELECT status FROM approvals WHERE run_id = ?", (run_id,)
    ).fetchall()
    statuses = [r["status"] for r in rows]
    if "pending" in statuses:
        status = "waiting_approval"
    elif all(s == "approved" for s in statuses):
        status = "completed"
    elif all(s == "rejected" for s in statuses):
        status = "rejected_by_human"
    else:
        status = "partially_completed"
    conn.execute("UPDATE agent_runs SET status = ? WHERE id = ?", (status, run_id))
