"""HTTP API routes for the FDE console.

The console walks the deployment story in order: audit the legacy mess,
migrate + reconcile, review uncertain merges, run the agent, approve exact
actions, inspect the outbox and audit trail. Routes are thin: all business
rules live in app.data, app.domain and app.agent.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException

from app.agent.service import decide_approval, run_agent
from app.api.schemas import AgentRunRequest, ApprovalDecision, ReviewDecision
from app.config import llm_settings
from app.data.audit import run_audit
from app.data.migration import run_migration
from app.data.store import audit, connect, init_db, now
from app.mcp.client import list_mcp_tools


def create_router(db_path: str | Path) -> APIRouter:
    router = APIRouter(prefix="/api", tags=["leadrescue"])

    @router.get("/state")
    def state() -> dict[str, Any]:
        with connect(db_path) as conn:

            def rows(query: str) -> list[dict[str, Any]]:
                return [dict(r) for r in conn.execute(query)]

            migration = conn.execute(
                "SELECT reconciliation FROM migration_runs ORDER BY id DESC LIMIT 1"
            ).fetchone()
            return {
                "legacy_leads": rows("SELECT * FROM legacy_leads ORDER BY legacy_id"),
                "leads": rows("SELECT * FROM leads ORDER BY full_name"),
                "projects": rows("SELECT * FROM projects ORDER BY name"),
                "quarantine": rows("SELECT * FROM quarantine ORDER BY id"),
                "merge_review": rows("SELECT * FROM merge_review ORDER BY id"),
                "approvals": rows("SELECT * FROM approvals ORDER BY id DESC"),
                "outbox": rows("SELECT * FROM message_log ORDER BY id DESC"),
                "site_visits": rows(
                    "SELECT sv.*, l.full_name FROM site_visits sv"
                    " JOIN leads l ON l.id = sv.lead_id ORDER BY sv.id DESC"
                ),
                "audit_log": rows("SELECT * FROM audit_log ORDER BY id DESC LIMIT 40"),
                "reconciliation": (
                    json.loads(migration["reconciliation"]) if migration else None
                ),
                "planner": {
                    "default": llm_settings().default_planner,
                    "llm_configured": llm_settings().configured,
                    "provider": llm_settings().provider,
                    "model": llm_settings().model or None,
                },
                "metrics": {
                    "clean_leads": conn.execute(
                        "SELECT COUNT(*) FROM leads"
                    ).fetchone()[0],
                    "opted_out_leads": conn.execute(
                        "SELECT COUNT(*) FROM leads WHERE consent_status='opted_out'"
                    ).fetchone()[0],
                    "messages_sent": conn.execute(
                        "SELECT COUNT(*) FROM message_log"
                    ).fetchone()[0],
                    "qualified_messages_sent": conn.execute(
                        "SELECT COUNT(*) FROM message_log"
                        " WHERE template='qualified_lead'"
                    ).fetchone()[0],
                    "pending_approvals": conn.execute(
                        "SELECT COUNT(*) FROM approvals WHERE status='pending'"
                    ).fetchone()[0],
                    "pending_merge_reviews": conn.execute(
                        "SELECT COUNT(*) FROM merge_review WHERE status='pending'"
                    ).fetchone()[0],
                },
            }

    @router.post("/audit")
    def audit_legacy() -> dict[str, Any]:
        return run_audit(db_path)

    @router.post("/migrate")
    def migrate() -> dict[str, Any]:
        return run_migration(db_path)

    @router.post("/reset")
    def reset() -> dict[str, Any]:
        init_db(db_path, reset=True)
        return {
            "status": "reset",
            "detail": "Legacy mess restored; clean model cleared.",
        }

    @router.post("/review/{review_id}/decision")
    def review_decision(review_id: int, body: ReviewDecision) -> dict[str, Any]:
        if body.decision not in {"merged", "kept_separate"}:
            raise HTTPException(422, "decision must be 'merged' or 'kept_separate'")
        with connect(db_path) as conn:
            row = conn.execute(
                "SELECT * FROM merge_review WHERE id = ?", (review_id,)
            ).fetchone()
            if not row:
                raise HTTPException(404, f"No merge review {review_id}")
            conn.execute(
                "INSERT INTO review_decisions (pair_key, decision, decided_by,"
                " decided_at) VALUES (?,?,?,?)"
                " ON CONFLICT(pair_key) DO UPDATE SET decision=excluded.decision,"
                " decided_by=excluded.decided_by, decided_at=excluded.decided_at",
                (row["pair_key"], body.decision, body.decided_by, now()),
            )
            audit(
                conn,
                "merge_review_decided",
                {
                    "pair_key": row["pair_key"],
                    "decision": body.decision,
                    "decided_by": body.decided_by,
                },
            )
        # Re-run migration so the human decision takes effect immediately.
        # Decisions persist, so future re-migrations keep respecting them.
        reconciliation = run_migration(db_path)
        return {"status": body.decision, "reconciliation": reconciliation}

    @router.get("/tools")
    async def tools() -> dict[str, Any]:
        return {"tools": await list_mcp_tools(db_path)}

    @router.post("/agent/run")
    async def agent_run(body: AgentRunRequest) -> dict[str, Any]:
        try:
            return await run_agent(
                db_path,
                body.lead_id,
                body.intent,
                body.project_id,
                body.visit_at,
                planner_mode=body.planner,
            )
        except RuntimeError as exc:
            raise HTTPException(400, str(exc)) from exc

    @router.post("/approvals/{approval_id}/approve")
    async def approve(approval_id: int, body: ApprovalDecision) -> dict[str, Any]:
        try:
            return await decide_approval(
                db_path, approval_id, True, body.actor_role, body.decided_by
            )
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(400, str(exc)) from exc

    @router.post("/approvals/{approval_id}/reject")
    async def reject(approval_id: int, body: ApprovalDecision) -> dict[str, Any]:
        try:
            return await decide_approval(
                db_path, approval_id, False, body.actor_role, body.decided_by
            )
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc

    return router
