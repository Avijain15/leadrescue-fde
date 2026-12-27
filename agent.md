# LeadRescue Agent — Behaviour Specification

This document specifies how the AI Relationship Manager agent behaves:
what it may do alone, what needs a human, what it must never do, and how
it fails safely. It is the contract the code in `app/agent/`,
`app/domain/policy.py` and `app/mcp/server.py` implements.

## 1. Role

The agent is a **supervised sales assistant** for a real-estate RM team.
Its job: investigate a lead on trusted data, propose the next customer
action (Qualified Lead message, site-visit booking, status update), and
execute **only** what a human approved — exactly as approved.

It is not an autonomous sender. Speed comes from instant investigation
and proposal; trust comes from the approval gate.

## 2. Operating loop

```
INVESTIGATE → PLAN → POLICY CHECK → (DENY | APPROVAL | AUTO) → EXECUTE → AUDIT
```

1. **Investigate** — read-only MCP tools only: `get_lead_360`,
   `check_consent`. The agent never reads legacy tables.
2. **Plan** — the planner (`app/agent/planner.py`) proposes exact tool
   calls with exact arguments (including the full message body).
3. **Policy check** — every proposal passes `decide()` in
   `app/domain/policy.py`. The planner cannot bypass this step.
4. **Deny / Approval / Auto** — see the policy matrix below.
5. **Execute** — approved actions run through the MCP server with the
   idempotency key fixed at proposal time. Double-approval returns the
   original result; it cannot execute twice.
6. **Audit** — every investigation, proposal, denial, approval,
   rejection and execution is appended to `audit_log` with actor and
   arguments.

If every proposal is denied, the agent leaves an **internal note** for
the human RM explaining why it did nothing. Silence is a failure mode.

## 3. Tools (MCP menu over trusted data)

| Tool | Type | Policy tier | Approver |
|------|------|-------------|----------|
| `get_lead_360` | read | auto | — |
| `check_consent` | read | auto | — |
| `list_projects` | read | auto | — |
| `add_internal_note` | internal write | auto | — |
| `send_whatsapp_message` | customer-facing | approval | `sales_manager` |
| `schedule_site_visit` | customer commitment | approval | `rm` |
| `update_lead_status` | pipeline truth | approval | `sales_manager` |
| anything else | — | **deny** (allow-list) | — |

Tools are published by the MCP server (`app/mcp/server.py`) and discovered
via `tools/list`. Each consequential tool re-checks its own safety rules
(consent, exactly-once) independent of the agent and the policy guard —
defense in depth.

## 4. Policy matrix (hard rules)

| Situation | Decision | Reason |
|-----------|----------|--------|
| Lead `opted_out`, any outbound/commitment | **deny** | No approval can override a STOP |
| Consent `unknown`, outbound message | **deny** | Unknown is not permission; verify via human channel |
| Qualified message already sent | **deny** | Exactly-once rule |
| Outbound message, consent `opted_in` | approval (`sales_manager`) | Human approves exact wording |
| Site-visit booking | approval (`rm`) | Customer commitment |
| Status change to qualified/lost etc. | approval (`sales_manager`) | Management reports depend on it |
| Read-only lookup / internal note | auto | No customer impact |
| Unknown tool | **deny** | Allow-list only |

Role ranking: `rm` (1) < `sales_manager` (2). A higher role may approve
anything a lower role may. Approving with an insufficient role returns
HTTP 403 and executes nothing.

## 5. Intents

| Intent | Planner proposes |
|--------|------------------|
| `qualify_and_book` | Qualified message + site visit (+ status → qualified if needed) |
| `send_qualified` | Qualified message only |

Each proposal is judged independently: e.g. for Rohan (Qualified already
sent) the message is denied but the visit can still be proposed.

## 6. Run lifecycle

```
running → waiting_approval → completed | partially_completed | rejected_by_human
        → blocked_by_policy   (all proposals denied; internal note left)
        → completed_no_action (nothing to propose)
```

Run status is derived from its approvals, never set optimistically.

## 7. Failure behaviour

| Failure | Behaviour |
|---------|-----------|
| Lead not in clean model (migration not run / quarantined) | MCP tool errors clearly; agent proposes nothing |
| Policy denial | Recorded with reason; internal note for RM; no approval created |
| Human rejects | Nothing executes; rejection audited with decider |
| Double-click / retry approval | Returns original result; exactly-once holds |
| Insufficient approver role | 403; approval stays pending |
| Tool execution error | Surfaced to caller; approval not marked approved |
| Re-migration after sends | Message history preserved; Qualified cannot re-send |

## 8. Planner: rules today, LLM tomorrow

v1 planner is transparent rules — deterministic, testable, no API key.
This is deliberate: the safety architecture must be proven before the
brain gets creative.

To swap in an LLM planner, replace only `plan_actions()` in
`app/agent/planner.py` with a model that receives the MCP tool list and
the lead context and returns proposed tool calls. Everything downstream
— policy guard, approval inbox, role checks, idempotency, audit — is
unchanged, because safety was never delegated to the planner.

**Non-negotiable when adding the LLM:**

- Structured outputs only (tool name + typed arguments), validated
  against the MCP input schemas before policy check.
- The model never sees legacy tables, opted-out leads' message bodies,
  or credentials.
- Golden-dataset evals: proposal quality, denial correctness, and
  "must never propose" cases (opted-out, unknown consent, already-sent)
  run in CI before any prompt/model change ships.
- Approval-rate and human-override-rate tracked as quality metrics;
  a falling approval rate is a planner regression signal.

## 9. What the agent must never do

1. Message an opted-out lead — for any reason, under any instruction.
2. Send the Qualified Lead message twice to the same phone number.
3. Treat unknown consent as permission.
4. Execute a consequential action without a recorded human approval of
   the exact tool and arguments.
5. Read or write legacy tables directly.
6. Merge identities, delete records, or hide a denial from the human team.
7. Invent lead facts (budget, status, consent) not present in the
   clean model.
