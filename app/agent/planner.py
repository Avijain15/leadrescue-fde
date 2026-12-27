"""The planner: decides WHICH actions to propose for a lead.

v1 is transparent rules, not an LLM, on purpose: every decision is
visible and testable without an API key. Swapping in an LLM later
changes only this module — policy, approvals, MCP tools and the audit
log stay exactly as they are. See agent.md.
"""

from __future__ import annotations

from typing import Any


def plan_actions(
    lead: dict[str, Any], intent: str, project_id: str | None, visit_at: str | None
) -> list[dict[str, Any]]:
    """Transparent planner. Returns proposed tool calls (not yet executed)."""
    name = lead["full_name"].split()[0]
    project_name = next(
        (p["name"] for p in lead.get("projects", []) if p["id"] == project_id),
        project_id or "our project",
    )
    proposals: list[dict[str, Any]] = []

    if intent in {"qualify_and_book", "send_qualified"}:
        proposals.append(
            {
                "tool_name": "send_whatsapp_message",
                "arguments": {
                    "lead_id": lead["id"],
                    "template": "qualified_lead",
                    "body": (
                        f"Hi {name}, good news — you are qualified for "
                        f"{project_name}. Our team will help you plan your "
                        f"site visit. Reply here if you need anything."
                    ),
                },
            }
        )
    if intent == "qualify_and_book" and project_id and visit_at:
        proposals.append(
            {
                "tool_name": "schedule_site_visit",
                "arguments": {
                    "lead_id": lead["id"],
                    "project_id": project_id,
                    "scheduled_at": visit_at,
                },
            }
        )
        if lead["status"] in {"new", "contacted"}:
            proposals.append(
                {
                    "tool_name": "update_lead_status",
                    "arguments": {"lead_id": lead["id"], "new_status": "qualified"},
                }
            )
    return proposals
