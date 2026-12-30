# LeadRescue FDE

**From messy legacy CRM to a safe AI Relationship Manager.**

A Forward Deployed Engineering project: a real-estate company wants an AI
agent on WhatsApp to qualify leads and book site visits, but its legacy CRM
data cannot be trusted — duplicate leads, free-text statuses, unreliable
consent, no record of who already got the Qualified Lead message.

LeadRescue fixes the deployment in FDE order:

1. **Audit** the legacy mess (measure, change nothing)
2. **Migrate + reconcile** into a clean, constraint-enforced data model
3. **Human review** for uncertain identity merges
4. **MCP tools** over trusted data only
5. **Agent + policy + human approval gates** for every consequential action
6. **Proof**: reconciliation report, outbox, append-only audit trail

📐 System design: [architecture.md](architecture.md) ·
🤖 Agent spec: [agent.md](agent.md) ·
✅ Manual test workbook: [docs/LeadRescue_Test_Workbook.xlsx](docs/LeadRescue_Test_Workbook.xlsx)

## Quickstart

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --port 8766
# open http://127.0.0.1:8766
```

Or with Docker:

```bash
docker compose up --build
# open http://127.0.0.1:8766
```

Run the tests:

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest tests -q
.venv/bin/ruff check app tests scripts
```

## Walk the story in the UI (in this order)

1. **Run legacy audit** — 12 legacy rows: 2 duplicate phone groups, 1
   invalid phone, 1 opt-out, 1 already-sent Qualified, 1 uncertain
   identity pair, orphan visits, bad dates. Nothing changes yet.
2. **Migrate + reconcile** — 12 legacy leads → 8 clean leads
   (3 duplicates merged, 1 quarantined). Every record accounted for.
3. **Merge review** — the two Priya Nairs: same name, same phone last-4,
   different numbers. You decide; automation refuses to guess identity.
4. **Run the agent on Aarav** — proposes the Qualified message + site
   visit via MCP. Nothing sends until you approve the exact actions.
   Try approving as RM first: outbound needs a sales manager.
5. **Run the agent on Sana** (opted out) and **Meera** (consent unknown)
   — policy denies in code. No approval can override a STOP.
6. **Run the agent on Rohan** — Qualified was already sent in the legacy
   system, so the agent cannot even propose resending it.
7. **Check the outbox + audit trail** — exactly what was sent, who
   approved it, and why the agent did everything it did.

## LLM planner (optional, real model)

The agent brain can be a real LLM — Gemini, OpenAI, or any
OpenAI-compatible endpoint (Groq, Ollama, ...). The LLM only *proposes*
structured actions; validation, policy and human approval still decide.

```bash
export GEMINI_API_KEY=...        # or OPENAI_API_KEY / LLM_API_KEY
.venv/bin/uvicorn app.main:app --port 8766
```

Then pick **Planner: LLM** in the console (or `auto`, the default: LLM
when a key is set, rules otherwise). No key = transparent rule planner,
so the project always runs end to end. LLM failures (timeout, malformed
JSON, invalid proposals) fall back to rules and are audited. The prompt
never contains the lead's phone or email. See `.env.example` and
[agent.md](agent.md#8-planner-llm-integration).

## Safety rules enforced in code, not prompts

- **Opt-out wins**: one STOP in any duplicate row = opted out everywhere.
- **Unknown consent is not permission**: no outbound until verified.
- **Qualified exactly once**: policy check + lead record + DB unique index.
- **Uncertain identity waits for a human**: exact phone auto-merges;
  same-name-same-last-4 does not.
- **Nothing silently disappears**: migrated, merged, or quarantined with
  a reason — reconciliation proves the arithmetic.
- **Approval is for the exact tool + arguments**, role-gated, with
  idempotency keys fixed at proposal time (double-approval ≠ double-send).

## Project structure

```
app/
├── main.py          # entrypoint: wires API + frontend
├── config.py        # environment-based configuration
├── api/             # thin HTTP routes + Pydantic schemas
├── agent/           # rule + LLM planners, validation, approval flow
├── domain/          # policy guard: auto / approval / deny + roles
├── mcp/             # MCP server (tools) + client
├── data/            # audit, migration, normalise, schema, seed, store
└── static/          # frontend: index.html, styles.css, app.js
tests/               # end-to-end tests (one promise per test)
docs/                # manual test workbook (Excel)
scripts/             # workbook generator
```

## Honest limitations (v1)

- Synthetic data, SQLite, messages land in an outbox table — no real
  WhatsApp sending. Swapping in the WhatsApp Business API changes one
  MCP tool (`send_whatsapp_message`).
- The LLM planner is optional and provider-agnostic; without a key the
  transparent rule planner runs. Either way, proposals pass validation,
  policy and human approval before anything executes.
- Identity resolution is phone-first. Production adds email/name scoring
  with the same rule: below the confidence threshold, a human decides.
- Production hardening path (PostgreSQL, SSO, tenancy, webhooks, evals)
  is laid out in [architecture.md](architecture.md#9-scaling--production-hardening-what-changes-at-a-real-customer).

## Exercises

1. Add a legacy row duplicating Vikram with consent `STOP`, reset,
   re-migrate, and predict his clean consent before checking. Why is
   that the only safe answer?
2. What breaks if same-name alone auto-merges? Which test catches it?
3. Add a `send_site_visit_reminder` template. Which policy tier and
   role should it get, and should it be exactly-once? Defend your choice.
4. Explain in one sentence why a jailbroken prompt cannot message Sana.
   Name the three code layers that stop it.
