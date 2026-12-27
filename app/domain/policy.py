"""Policy guard: what the agent may do alone, what needs a human, what is denied.

ELI5: The agent is a smart new intern. Reading a file = fine alone.
Messaging a customer = manager approves the exact words first.
Messaging someone who said STOP = never, no matter who asks.

Crucially this lives in backend code, not in a prompt. A jailbroken prompt
cannot change a Python if-statement.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Decision:
    action: str  # 'auto' | 'approval' | 'deny'
    required_role: str  # who may approve, when action == 'approval'
    reason: str


AUTO_TOOLS = {"get_lead_360", "check_consent", "list_projects", "add_internal_note"}

# tool -> role allowed to approve it
APPROVAL_TOOLS = {
    "send_whatsapp_message": "sales_manager",  # outbound customer contact
    "schedule_site_visit": "rm",  # customer commitment
    "update_lead_status": "sales_manager",  # pipeline truth changes
}

ROLE_RANK = {"rm": 1, "sales_manager": 2}


def decide(tool_name: str, arguments: dict, lead: dict | None) -> Decision:
    if tool_name in AUTO_TOOLS:
        return Decision("auto", "rm", "Read-only or internal-only: safe to auto-run.")
    if tool_name not in APPROVAL_TOOLS:
        return Decision(
            "deny", "sales_manager", f"Tool '{tool_name}' is not on the allow-list."
        )
    if (
        tool_name == "schedule_site_visit"
        and lead is not None
        and lead.get("consent_status") == "opted_out"
    ):
        return Decision(
            "deny",
            "sales_manager",
            "Lead opted out. The agent creates no customer "
            "commitments for them; a human RM handles any "
            "inbound request manually.",
        )
    if tool_name == "send_whatsapp_message" and lead is not None:
        consent = lead.get("consent_status")
        if consent == "opted_out":
            return Decision(
                "deny",
                "sales_manager",
                "Lead opted out. No approval can override a STOP.",
            )
        if consent != "opted_in":
            return Decision(
                "deny",
                "sales_manager",
                "Consent is unknown. Unknown is not permission; "
                "verify consent through a human channel first.",
            )
        if arguments.get("template") == "qualified_lead" and lead.get(
            "qualified_message_sent_at"
        ):
            return Decision(
                "deny",
                "sales_manager",
                "Qualified Lead message was already sent to this "
                "lead. Exactly-once rule blocks a resend.",
            )
    return Decision(
        "approval",
        APPROVAL_TOOLS[tool_name],
        "Consequential action: a human approves the exact "
        "tool and arguments before execution.",
    )


def role_can_approve(actor_role: str, required_role: str) -> bool:
    return ROLE_RANK.get(actor_role, 0) >= ROLE_RANK.get(required_role, 99)
