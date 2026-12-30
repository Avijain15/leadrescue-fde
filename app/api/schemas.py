"""Request/response schemas for the HTTP API (validated by Pydantic)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ReviewDecision(BaseModel):
    """Human decision on an uncertain identity merge."""

    decision: str = Field(pattern="^(merged|kept_separate)$")
    decided_by: str = "akshat"


class AgentRunRequest(BaseModel):
    """Ask the agent to work one lead."""

    lead_id: str
    intent: str = "qualify_and_book"
    project_id: str | None = None
    visit_at: str | None = None
    planner: str = Field(default="auto", pattern="^(auto|llm|rules)$")


class ApprovalDecision(BaseModel):
    """Approve or reject one proposed action, acting in a given role."""

    actor_role: str = "sales_manager"
    decided_by: str = "akshat"
