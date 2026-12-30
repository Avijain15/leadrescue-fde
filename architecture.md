# LeadRescue FDE — System Design & Architecture

> From messy legacy CRM to a safe AI Relationship Manager.
> The FDE order of operations: **measure the mess → make data trustworthy →
> expose safe tools → gate consequential actions → prove it with evidence.**

## 1. Problem statement

A real-estate company with 70+ projects wants an AI Relationship Manager on
WhatsApp to respond instantly, qualify leads and book site visits. It cannot
safely deploy one because its legacy CRM data cannot be trusted:

- the same lead exists multiple times with different phone formats/statuses
- site visits are recorded as free text (`next Sunday maybe`)
- consent/opt-out is unreliable (one row says `hot`, another says `STOP`)
- there is no record of who already received the Qualified Lead message

Result: RMs waste time on duplicate/stale leads, customers receive repeated
or wrong messages, opted-out people risk being contacted, and management
cannot tell which leads are genuinely qualified.

**Design goal:** an agent that acts instantly *within* policy and human
approval gates, on data that has been made trustworthy first — so speed
never comes at the cost of spamming or misqualifying a single lead.

## 2. Design principles (how an FDE thinks)

| # | Principle | Where it shows up in this system |
|---|-----------|----------------------------------|
| 1 | Outcome first, technology second | Success = qualified site visits, not "a chatbot" |
| 2 | Measure before touching | Phase 1 audit changes nothing, only counts flaws |
| 3 | Data trust before agent autonomy | Agent only sees the clean model, never legacy tables |
| 4 | Safety in code, not prompts | Policy guard + tool-level checks + DB constraints |
| 5 | Automation stops where identity is unsure | Uncertain merges wait for a human |
| 6 | Nothing silently disappears | Reconciliation: migrated + merged + quarantined = legacy |
| 7 | Exactly-once for customer-facing sends | Idempotency keys + partial unique index |
| 8 | Every action is explainable | Append-only audit log (the CCTV) |

## 3. System overview

```mermaid
flowchart LR
    subgraph Legacy["Legacy CRM (junk drawer)"]
        L1[legacy_leads]
        L2[legacy_site_visits]
        L3[legacy_interactions]
    end
    subgraph Data["Data layer (app/data)"]
        A[Audit<br/>measure flaws]
        N[Normalise<br/>phone/status/consent/budget/date]
        M[Migrate + Reconcile<br/>entity resolution]
        Q[Quarantine<br/>with reasons]
        R[Merge review<br/>human decides]
    end
    subgraph Clean["Clean model (trusted)"]
        C1[leads]
        C2[projects / lead_projects]
        C3[site_visits]
        C4[interactions]
    end
    subgraph AgentLayer["Agent layer"]
        P[Planner<br/>proposes actions]
        G[Policy guard<br/>auto / approval / deny]
        AP[Approval inbox<br/>exact tool + arguments]
    end
    subgraph MCP["MCP server (app/mcp)"]
        T[get_lead_360 · check_consent<br/>send_whatsapp_message<br/>schedule_site_visit<br/>update_lead_status · add_internal_note]
    end
    UI[FDE Console<br/>frontend] --> API[FastAPI<br/>app/api]
    API --> A
    API --> M
    API --> P
    L1 & L2 & L3 --> A --> N --> M
    M --> C1 & C2 & C3 & C4
    M --> Q
    M --> R
    P --> G --> AP --> T
    T --> C1 & C3
    T --> O[(message_log / outbox)]
    G -.-> AL[(audit_log)]
    AP -.-> AL
    M -.-> AL
```

### Layer responsibilities

| Layer | Package | Responsibility | Must never do |
|-------|---------|----------------|---------------|
| Frontend | `app/static/` | FDE console: walk the 6 phases, approve/reject, inspect proof | Hold business rules |
| API | `app/api/` | Thin HTTP routes + validated schemas | Contain policy/data logic |
| Agent | `app/agent/` | Planner proposes; service runs approval flow | Execute unapproved consequential actions |
| Domain | `app/domain/` | Policy guard: auto / approval / deny + roles | Depend on HTTP or DB details |
| MCP | `app/mcp/` | Tool menu over clean data; tools re-check safety | Expose legacy tables or raw SQL |
| Data | `app/data/` | Audit, normalise, migrate, reconcile, store | Guess identity or consent |

Dependency rule: outer layers depend on inner layers, never the reverse.
`app/domain/policy.py` imports nothing from the rest of the app, so the
safety rules can be unit-tested in isolation and reused by any caller.

## 4. Data model

### Legacy (no constraints — that is the problem)

`legacy_leads`, `legacy_site_visits`, `legacy_interactions` — every column
free text, duplicates allowed, orphans allowed, consent unreliable.

### Clean model (constraints everywhere — that is the fix)

```mermaid
erDiagram
    leads ||--o{ lead_projects : interested_in
    projects ||--o{ lead_projects : has
    leads ||--o{ site_visits : books
    projects ||--o{ site_visits : hosts
    leads ||--o{ interactions : has
    leads {
        text id PK "LEAD-<phone last 10>"
        text phone_e164 UK "+91XXXXXXXXXX"
        text status "CHECK enum"
        text consent_status "CHECK opted_in/opted_out/unknown"
        int budget_inr "parsed from '1.2 Cr'"
        int source_row_count "legacy rows merged"
        text qualified_message_sent_at "exactly-once anchor"
    }
    site_visits {
        int id PK
        text scheduled_at "ISO datetime"
        text status "CHECK enum"
        text legacy_ref UK
        text idempotency_key UK
    }
```

Key modelling decisions:

- **Phone (E.164) is the identity key.** Exact normalised-phone match =
  same person, safe to auto-merge. Anything weaker goes to human review.
- **Consent is a first-class fact** with three states. `unknown` is
  deliberately distinct from `opted_in`: unknown is not permission.
- **Opt-out wins over everything.** If any duplicate row says STOP, the
  merged lead is `opted_out`, even if another row says `hot`.
- **Furthest status wins** when duplicates disagree (`qualified` beats
  `new`), because sales progress should not be lost in a merge.
- **Money/budget is an integer** (rupees), parsed from `1.2 Cr`, `85L`,
  `Rs 90,00,000`. No floats for money, ever.

### Operations tables

`quarantine` (bad records + reasons), `merge_review` + `review_decisions`
(human identity decisions that survive re-migration), `migration_runs`
(reconciliation history), `message_log` (outbox + exactly-once index),
`agent_runs`, `approvals`, `audit_log` (append-only), `internal_notes`.

## 5. Core flows

### 5.1 Audit → Migrate → Reconcile

```mermaid
sequenceDiagram
    participant FDE
    participant API
    participant Data as app/data
    FDE->>API: POST /api/audit
    API->>Data: run_audit()
    Data-->>FDE: flaw counts (nothing changed)
    FDE->>API: POST /api/migrate
    API->>Data: run_migration()
    Note over Data: normalise → union-find entity resolution<br/>exact phone merges, uncertain → review<br/>invalid → quarantine
    Data-->>FDE: reconciliation report<br/>12 = 8 clean + 3 merged + 1 quarantined
```

Entity resolution uses union-find: rows union on exact normalised phone,
plus any pair a human previously approved in merge review. Migration is
**idempotent and re-runnable**: clean tables rebuild deterministically,
while `review_decisions` and Qualified-message history are preserved, so
re-running can never resurrect a duplicate or re-send a Qualified message.

### 5.2 Agent run with human approval gates

```mermaid
sequenceDiagram
    participant RM as Human (RM / Manager)
    participant Agent as app/agent
    participant Policy as app/domain
    participant MCP as MCP server
    participant DB as Clean model
    Agent->>MCP: get_lead_360 + check_consent (auto)
    MCP->>DB: read trusted lead
    Agent->>Agent: planner proposes exact actions
    Agent->>Policy: decide(tool, arguments, lead)
    alt denied (opted out / unknown consent / already sent)
        Policy-->>Agent: deny + reason
        Agent->>MCP: add_internal_note (auto) — human sees why
    else approval required
        Policy-->>Agent: approval + required role
        Agent-->>RM: approval inbox (exact tool + arguments)
        RM->>Agent: approve (role-checked) / reject
        Agent->>MCP: execute approved tool exactly once
        MCP->>DB: re-check consent + exactly-once, then write
    end
    Note over Agent,DB: every step appended to audit_log
```

### 5.3 Safety enforcement — three layers, one promise

| Promise | Layer 1: Policy guard | Layer 2: MCP tool | Layer 3: Database |
|---------|----------------------|-------------------|-------------------|
| Never message opted-out | `decide()` denies | `send_whatsapp_message` raises | consent CHECK constraint |
| Qualified exactly once | denies if already sent | checks `qualified_message_sent_at` | partial unique index on `message_log(phone)` |
| No double-send on retry | idempotency key fixed at proposal | returns existing row for same key | `UNIQUE(idempotency_key)` |
| Only known tools run | allow-list, unknown = deny | only published MCP tools exist | — |
| Right human approves | role rank check (`rm` < `sales_manager`) | — | approval record stores decider |

A jailbroken prompt cannot change a Python `if` statement, a tool
implementation, or a SQLite unique index. That is the point.

## 6. API surface

| Method | Route | Purpose |
|--------|-------|---------|
| GET | `/` | FDE console (frontend) |
| GET | `/health` | Liveness check |
| GET | `/api/state` | Everything the console renders |
| POST | `/api/audit` | Phase 1: measure legacy flaws |
| POST | `/api/migrate` | Phase 2: migrate + reconciliation report |
| POST | `/api/reset` | Restore the legacy mess (demo) |
| POST | `/api/review/{id}/decision` | Human merge decision, applied immediately |
| GET | `/api/tools` | MCP tool discovery (`tools/list`) |
| POST | `/api/agent/run` | Investigate + propose (never sends directly) |
| POST | `/api/approvals/{id}/approve` | Role-checked approval → execute once |
| POST | `/api/approvals/{id}/reject` | Reject → nothing executes |

Interactive docs at `/docs` (OpenAPI) when the server is running.

## 7. Frontend

Vanilla HTML/CSS/JS (`app/static/index.html`, `styles.css`, `app.js`) —
no build step, so the whole system runs with one command. The console is
organised as the 6 FDE phases with a "why" note on every panel, preset
scenarios (Aarav / Sana / Rohan / Meera), an approval inbox showing exact
tool arguments, outbox, site visits and the audit trail. In production
this becomes a React/Next.js RM console; the API contract stays the same.

## 8. Technology choices & trade-offs

| Choice | Why here | Production upgrade path |
|--------|----------|------------------------|
| Python + FastAPI | Fast to build, typed, OpenAPI for free | Same; add auth (SSO/OIDC), rate limits |
| SQLite | Zero-setup, constraints + indexes still real | PostgreSQL (same schema, `pgvector` if RAG joins) |
| MCP over stdio | Real protocol, local-host pattern (Claude Desktop/Cursor style) | MCP over HTTP/SSE behind customer firewall |
| Dual planner | Rules (deterministic, no key) + LLM (Gemini/OpenAI-compatible) behind one interface | Fine-tuned / multi-model routing; evals gate every change |
| Outbox table | Inspect exactly what would be sent | WhatsApp Business API / AiSensy / Zoho SalesIQ |
| Vanilla JS frontend | One-command run, no build toolchain | React + TypeScript RM console |

## 9. Scaling & production hardening (what changes at a real customer)

1. **Ingestion:** legacy CRM export → scheduled ELT (incremental, CDC if
   available) instead of one-shot seed; schema-drift alerts on new
   free-text values.
2. **Identity resolution:** add email + name-similarity scoring with a
   confidence threshold; below threshold → same human review queue.
3. **Tenancy & security:** per-customer isolation, SSO (SAML/OIDC),
   secrets in a vault, PII encryption at rest, role-based access synced
   from the customer's IdP.
4. **Messaging:** WhatsApp template approval workflow, delivery/read
   webhooks updating `message_log`, opt-out webhook writing consent
   events in real time.
5. **Agent quality:** LLM planner is live behind validation + policy + approval; golden-dataset evals for proposals,
   approval-rate and override-rate dashboards, cost/latency tracing.
6. **Reliability:** queue-backed execution with retries (idempotency keys
   already make this safe), dead-letter queue, SLOs on first response.

## 10. Testing strategy

- **End-to-end tests** (`tests/test_e2e.py`, 12 tests): each test is one
  promise to the customer — reconciliation arithmetic, opt-out wins,
  exactly-once under double-approval, role enforcement, blocked runs
  leaving internal notes, reset restoring the demo.
- **Manual workflow workbook** (`docs/LeadRescue_Test_Workbook.xlsx`):
  step-by-step scenarios with expected results to tick off in the UI.
- **CI** (`.github/workflows/ci.yml`): ruff lint + pytest on every push.

## 11. Repository layout

```
leadrescue-fde/
├── architecture.md          # this file — system design
├── agent.md                 # agent behaviour spec
├── README.md                # quickstart + guided walkthrough
├── pyproject.toml           # project metadata, ruff + pytest config
├── requirements.txt         # runtime dependencies
├── requirements-dev.txt     # test/lint/excel tooling
├── Dockerfile               # containerised run
├── docker-compose.yml
├── app/
│   ├── main.py              # entrypoint: wires API + frontend
│   ├── config.py            # env-based configuration
│   ├── api/                 # routes.py, schemas.py
│   ├── agent/               # planner.py, service.py
│   ├── domain/              # policy.py (safety rules)
│   ├── mcp/                 # server.py (tools), client.py
│   ├── data/                # audit, migration, normalize, schema, seed, store
│   └── static/              # index.html, styles.css, app.js
├── tests/test_e2e.py
├── docs/LeadRescue_Test_Workbook.xlsx
└── scripts/make_test_workbook.py
```
