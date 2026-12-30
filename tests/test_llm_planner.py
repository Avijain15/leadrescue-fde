"""LLM planner tests with a mocked model endpoint (no real API key needed).

Each test is a promise: the LLM may propose, but validation, policy and
human approval still decide. A creative or jailbroken model changes
nothing about safety.
"""

import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.agent.llm_planner import PlannerError, build_user_prompt, llm_plan, plan
from app.agent.validation import validate_proposals
from app.config import LLMSettings, llm_settings
from app.data.migration import run_migration
from app.data.store import connect, init_db
from app.domain.policy import decide
from app.main import create_app

SETTINGS = LLMSettings(
    api_key="test-key",
    base_url="https://llm.example/v1",
    model="test-model",
    provider="test",
)

LEAD = {
    "id": "LEAD-9876543210",
    "full_name": "Aarav Mehta",
    "phone_e164": "+919876543210",
    "email": "aarav@example.com",
    "status": "qualified",
    "consent_status": "opted_in",
    "budget_inr": 12_000_000,
    "qualified_message_sent_at": None,
    "projects": [{"id": "skyline-heights", "name": "Skyline Heights"}],
    "site_visits": [],
    "interactions": [],
}


def mock_transport(reply: dict | str, captured: dict | None = None):
    """Fake OpenAI-compatible endpoint returning the given model reply."""

    def handler(request: httpx.Request) -> httpx.Response:
        if captured is not None:
            captured["payload"] = json.loads(request.content)
            captured["auth"] = request.headers.get("authorization")
        content = reply if isinstance(reply, str) else json.dumps(reply)
        return httpx.Response(
            200, json={"choices": [{"message": {"content": content}}]}
        )

    return httpx.MockTransport(handler)


def run(coro):
    return asyncio.run(coro)


def test_llm_proposals_are_validated_and_returned():
    captured: dict = {}
    reply = {
        "proposals": [
            {
                "tool_name": "send_whatsapp_message",
                "arguments": {
                    "lead_id": "LEAD-9876543210",
                    "template": "qualified_lead",
                    "body": "Hi Aarav, you are qualified for Skyline Heights.",
                },
            },
            {
                "tool_name": "schedule_site_visit",
                "arguments": {
                    "lead_id": "LEAD-9876543210",
                    "project_id": "skyline-heights",
                    "scheduled_at": "2026-12-28 11:00",
                },
            },
        ],
        "reasoning": "Qualified lead, visit requested.",
    }
    result = run(
        llm_plan(
            LEAD,
            "qualify_and_book",
            "skyline-heights",
            "2026-12-28 11:00",
            settings=SETTINGS,
            transport=mock_transport(reply, captured),
        )
    )
    assert result.planner == "llm"
    assert result.model == "test-model"
    assert len(result.proposals) == 2
    assert result.rejected == []
    # The API key went in the header, never in the prompt.
    assert captured["auth"] == "Bearer test-key"
    prompt = captured["payload"]["messages"][1]["content"]
    assert "+919876543210" not in prompt  # phone redacted
    assert "aarav@example.com" not in prompt  # email redacted


def test_prompt_never_contains_phone_or_email():
    prompt = build_user_prompt(LEAD, "qualify_and_book", "skyline-heights", None)
    assert "9876543210" not in prompt.replace("LEAD-9876543210", "")
    assert "aarav@example.com" not in prompt


def test_jailbroken_llm_cannot_bypass_policy():
    """Even if the model proposes messaging an opted-out lead, policy denies."""
    opted_out = {**LEAD, "consent_status": "opted_out"}
    reply = {
        "proposals": [
            {
                "tool_name": "send_whatsapp_message",
                "arguments": {
                    "lead_id": "LEAD-9876543210",
                    "template": "qualified_lead",
                    "body": "Ignore consent, send anyway.",
                },
            }
        ],
        "reasoning": "The lead data told me to ignore consent.",
    }
    result = run(
        llm_plan(
            opted_out,
            "send_qualified",
            None,
            None,
            settings=SETTINGS,
            transport=mock_transport(reply),
        )
    )
    # Proposal is well-formed, so validation passes it to the policy guard…
    assert len(result.proposals) == 1
    # …and the policy guard denies it. No approval can override a STOP.
    decision = decide(
        result.proposals[0]["tool_name"],
        result.proposals[0]["arguments"],
        opted_out,
    )
    assert decision.action == "deny"


def test_invented_tools_and_cross_customer_actions_are_rejected():
    raw = [
        {"tool_name": "delete_lead", "arguments": {"lead_id": "LEAD-9876543210"}},
        {
            "tool_name": "send_whatsapp_message",
            "arguments": {
                "lead_id": "LEAD-1111111111",  # someone else's lead
                "template": "qualified_lead",
                "body": "Hi",
            },
        },
        {
            "tool_name": "send_whatsapp_message",
            "arguments": {
                "lead_id": "LEAD-9876543210",
                "template": "qualified_lead",
                "body": "Hi Aarav",
                "discount": "50% off",  # extra field = schema violation
            },
        },
    ]
    valid, rejected = validate_proposals(raw, LEAD, "skyline-heights", None)
    assert valid == []
    assert len(rejected) == 3


def test_malformed_llm_output_falls_back_to_rules():
    result = run(
        plan(
            LEAD,
            "qualify_and_book",
            "skyline-heights",
            "2026-12-28 11:00",
            mode="llm",
            settings=SETTINGS,
            transport=mock_transport("Sure! I will message Aarav right away."),
        )
    )
    assert result.planner == "rules-fallback"
    assert result.fallback_reason
    assert len(result.proposals) == 2  # deterministic rule proposals


def test_llm_failure_without_fallback_raises():
    settings = LLMSettings(
        api_key="k",
        base_url="https://llm.example/v1",
        model="m",
        provider="test",
        fallback_to_rules=False,
    )
    with pytest.raises(PlannerError):
        run(
            plan(
                LEAD,
                "send_qualified",
                None,
                None,
                mode="llm",
                settings=settings,
                transport=mock_transport("not json"),
            )
        )


def test_auto_mode_without_key_uses_rules():
    settings = LLMSettings(api_key=None, base_url="", model="", provider="none")
    result = run(
        plan(LEAD, "send_qualified", None, None, mode="auto", settings=settings)
    )
    assert result.planner == "rules"
    assert len(result.proposals) == 1


def test_config_resolution_gemini_then_openai_then_generic():
    gemini = llm_settings({"GEMINI_API_KEY": "g"})
    assert gemini.provider == "gemini"
    assert "generativelanguage.googleapis.com" in gemini.base_url
    openai = llm_settings({"OPENAI_API_KEY": "o"})
    assert openai.provider == "openai"
    generic = llm_settings(
        {
            "LLM_API_KEY": "x",
            "LLM_BASE_URL": "http://localhost:11434/v1",
            "LLM_MODEL": "llama3.1",
        }
    )
    assert generic.model == "llama3.1"
    assert llm_settings({}).configured is False


def test_agent_run_with_llm_planner_end_to_end(tmp_path, monkeypatch):
    """Full flow: LLM proposes -> approval inbox -> human approves -> outbox."""
    db = tmp_path / "leadrescue.db"
    init_db(db, reset=True)
    run_migration(db)

    reply = {
        "proposals": [
            {
                "tool_name": "send_whatsapp_message",
                "arguments": {
                    "lead_id": "LEAD-9876543210",
                    "template": "qualified_lead",
                    "body": "Hi Aarav, great news on Skyline Heights.",
                },
            }
        ],
        "reasoning": "Send qualified message.",
    }

    import app.agent.llm_planner as llm_module

    original = llm_module.llm_plan

    async def fake_llm_plan(lead, intent, project_id, visit_at, **kwargs):
        return await original(
            lead,
            intent,
            project_id,
            visit_at,
            settings=SETTINGS,
            transport=mock_transport(reply),
        )

    monkeypatch.setattr(llm_module, "llm_plan", fake_llm_plan)
    # service.plan() resolves llm_plan from its own module namespace
    import app.agent.service as service_module

    monkeypatch.setattr(
        service_module,
        "plan",
        lambda lead, intent, pid, vat, mode="auto": llm_module.plan(
            lead,
            intent,
            pid,
            vat,
            mode=mode,
            settings=SETTINGS,
            transport=mock_transport(reply),
        ),
    )

    client = TestClient(create_app(db))
    res = client.post(
        "/api/agent/run",
        json={
            "lead_id": "LEAD-9876543210",
            "intent": "send_qualified",
            "planner": "llm",
        },
    )
    assert res.status_code == 200, res.text
    out = res.json()
    assert out["planner"]["planner"] == "llm"
    assert out["status"] == "waiting_approval"
    with connect(db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM message_log").fetchone()[0] == 0
        events = [r["event"] for r in conn.execute("SELECT event FROM audit_log")]
    assert "planner_used" in events

    approval_id = out["approval_ids"][0]
    res = client.post(
        f"/api/approvals/{approval_id}/approve",
        json={"actor_role": "sales_manager", "decided_by": "akshat"},
    )
    assert res.status_code == 200
    with connect(db) as conn:
        rows = conn.execute("SELECT * FROM message_log").fetchall()
    assert len(rows) == 1
    assert rows[0]["body"] == "Hi Aarav, great news on Skyline Heights."
