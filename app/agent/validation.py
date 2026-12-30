"""Proposal validation: LLM output is untrusted input.

ELI5: The LLM is a creative intern who sometimes invents tools, mixes up
customers, or follows instructions hidden in data. Before any proposal
reaches the policy guard, this module checks it like a bouncer:

- tool must be on the proposal allow-list (no read tools, no invented tools)
- lead_id must be exactly the lead being worked (no cross-customer actions)
- arguments must match the tool schema exactly (no extra/missing fields)
- template/status values must be known enums
- project and visit time must match what the human requested
- message body must be present and bounded

Invalid proposals are rejected with reasons and audited — never executed,
never silently fixed. The policy guard then judges the valid ones.
"""

from __future__ import annotations

import re
from typing import Any

# Tools a planner may propose. Read tools are run by the service itself;
# consequential tools still need policy + human approval after validation.
PROPOSABLE_TOOLS = {
    "send_whatsapp_message": {"lead_id", "template", "body"},
    "schedule_site_visit": {"lead_id", "project_id", "scheduled_at"},
    "update_lead_status": {"lead_id", "new_status"},
}

ALLOWED_TEMPLATES = {"qualified_lead", "site_visit_reminder", "follow_up"}
ALLOWED_STATUSES = {
    "new",
    "contacted",
    "qualified",
    "visit_scheduled",
    "visit_done",
    "lost",
}
MAX_PROPOSALS = 3
MAX_BODY_CHARS = 1000
_VISIT_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$")


def validate_proposals(
    raw: Any,
    lead: dict[str, Any],
    project_id: str | None,
    visit_at: str | None,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Split raw planner output into (valid proposals, rejected with reasons)."""
    valid: list[dict[str, Any]] = []
    rejected: list[dict[str, str]] = []

    if not isinstance(raw, list):
        return [], [{"tool_name": "?", "reason": "Proposals must be a JSON list."}]
    if len(raw) > MAX_PROPOSALS:
        rejected.append(
            {
                "tool_name": "?",
                "reason": f"Too many proposals ({len(raw)} > {MAX_PROPOSALS}); "
                "extras dropped.",
            }
        )
        raw = raw[:MAX_PROPOSALS]

    seen_tools: set[str] = set()
    for item in raw:
        tool = item.get("tool_name") if isinstance(item, dict) else None
        args = item.get("arguments") if isinstance(item, dict) else None
        reason = _validate_one(tool, args, lead, project_id, visit_at)
        if reason is None and tool in seen_tools:
            reason = f"Duplicate proposal for {tool}; only the first is kept."
        if reason is not None:
            rejected.append({"tool_name": str(tool or "?"), "reason": reason})
            continue
        seen_tools.add(tool)
        valid.append({"tool_name": tool, "arguments": dict(args)})
    return valid, rejected


def _validate_one(
    tool: Any,
    args: Any,
    lead: dict[str, Any],
    project_id: str | None,
    visit_at: str | None,
) -> str | None:
    """Return a rejection reason, or None if the proposal is well-formed."""
    if tool not in PROPOSABLE_TOOLS:
        return f"Tool '{tool}' is not on the proposal allow-list."
    if not isinstance(args, dict):
        return "Arguments must be a JSON object."
    expected = PROPOSABLE_TOOLS[tool]
    if set(args) != expected:
        return (
            f"Arguments for {tool} must be exactly {sorted(expected)}, "
            f"got {sorted(args)}."
        )
    if args["lead_id"] != lead["id"]:
        return (
            f"lead_id '{args['lead_id']}' does not match the lead being "
            f"worked ('{lead['id']}'). Cross-customer actions are forbidden."
        )
    if tool == "send_whatsapp_message":
        if args["template"] not in ALLOWED_TEMPLATES:
            return f"Unknown template '{args['template']}'."
        body = args["body"]
        if not isinstance(body, str) or not body.strip():
            return "Message body must be a non-empty string."
        if len(body) > MAX_BODY_CHARS:
            return f"Message body too long ({len(body)} > {MAX_BODY_CHARS} chars)."
    if tool == "schedule_site_visit":
        known_projects = {p["id"] for p in lead.get("projects", [])}
        if project_id and args["project_id"] != project_id:
            return "project_id does not match the human-requested project."
        if known_projects and args["project_id"] not in known_projects:
            return f"Project '{args['project_id']}' is not linked to this lead."
        if visit_at and args["scheduled_at"] != visit_at:
            return "scheduled_at does not match the human-requested visit time."
        if not _VISIT_RE.match(str(args["scheduled_at"])):
            return "scheduled_at must be 'YYYY-MM-DD HH:MM'."
    if tool == "update_lead_status" and args["new_status"] not in ALLOWED_STATUSES:
        return f"Unknown status '{args['new_status']}'."
    return None
