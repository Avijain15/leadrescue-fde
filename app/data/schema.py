"""Database schema: legacy tables vs clean model vs operations tables.

Legacy tables have no constraints — that is the problem. Clean tables
use CHECK/UNIQUE/foreign-key constraints so the database itself rejects
bad data. Operations tables hold approvals, message history and audit.
"""

from __future__ import annotations

LEGACY_SCHEMA = """
CREATE TABLE IF NOT EXISTS legacy_leads (
    legacy_id INTEGER PRIMARY KEY,
    full_name TEXT, phone TEXT, email TEXT, project_name TEXT,
    status TEXT, budget TEXT, consent TEXT, qualified_msg_sent TEXT,
    source TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS legacy_site_visits (
    legacy_id INTEGER PRIMARY KEY,
    legacy_lead_id INTEGER, project_name TEXT, visit_when TEXT, visit_status TEXT
);
CREATE TABLE IF NOT EXISTS legacy_interactions (
    legacy_id INTEGER PRIMARY KEY,
    legacy_lead_id INTEGER, channel TEXT, summary TEXT, happened_at TEXT
);
"""

CLEAN_SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY, name TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS leads (
    id TEXT PRIMARY KEY,
    full_name TEXT NOT NULL,
    phone_e164 TEXT NOT NULL UNIQUE,
    email TEXT,
    status TEXT NOT NULL CHECK (status IN
        ('new','contacted','qualified','visit_scheduled','visit_done','lost')),
    budget_inr INTEGER CHECK (budget_inr IS NULL OR budget_inr > 0),
    consent_status TEXT NOT NULL CHECK (consent_status IN
        ('opted_in','opted_out','unknown')),
    source_row_count INTEGER NOT NULL DEFAULT 1,
    qualified_message_sent_at TEXT,
    migrated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS lead_projects (
    lead_id TEXT NOT NULL REFERENCES leads(id),
    project_id TEXT NOT NULL REFERENCES projects(id),
    PRIMARY KEY (lead_id, project_id)
);
CREATE TABLE IF NOT EXISTS site_visits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id TEXT NOT NULL REFERENCES leads(id),
    project_id TEXT NOT NULL REFERENCES projects(id),
    scheduled_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN
        ('scheduled','completed','no_show','cancelled')),
    legacy_ref TEXT UNIQUE,
    idempotency_key TEXT UNIQUE
);
CREATE TABLE IF NOT EXISTS interactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id TEXT NOT NULL REFERENCES leads(id),
    channel TEXT NOT NULL, summary TEXT NOT NULL,
    legacy_ref TEXT UNIQUE
);
CREATE TABLE IF NOT EXISTS quarantine (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    legacy_table TEXT NOT NULL, legacy_id INTEGER NOT NULL,
    reason TEXT NOT NULL, payload TEXT NOT NULL,
    UNIQUE (legacy_table, legacy_id)
);
CREATE TABLE IF NOT EXISTS merge_review (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pair_key TEXT NOT NULL UNIQUE,
    legacy_ids TEXT NOT NULL, reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending','merged','kept_separate')),
    decided_by TEXT
);
"""

OPS_SCHEMA = """
CREATE TABLE IF NOT EXISTS review_decisions (
    pair_key TEXT PRIMARY KEY,
    decision TEXT NOT NULL CHECK (decision IN ('merged','kept_separate')),
    decided_by TEXT NOT NULL, decided_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS migration_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ran_at TEXT NOT NULL, reconciliation TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS message_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id TEXT NOT NULL, phone_e164 TEXT NOT NULL,
    template TEXT NOT NULL, body TEXT NOT NULL,
    idempotency_key TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL
);
-- The Qualified Lead message may exist at most once per phone number,
-- enforced by the database itself, not by agent good behaviour.
CREATE UNIQUE INDEX IF NOT EXISTS one_qualified_per_phone
    ON message_log (phone_e164) WHERE template = 'qualified_lead';
CREATE TABLE IF NOT EXISTS internal_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id TEXT NOT NULL, note TEXT NOT NULL,
    idempotency_key TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS agent_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id TEXT, intent TEXT NOT NULL, status TEXT NOT NULL,
    summary TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS approvals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES agent_runs(id),
    tool_name TEXT NOT NULL, arguments TEXT NOT NULL,
    required_role TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending','approved','rejected')),
    decided_by TEXT, result TEXT,
    idempotency_key TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER, event TEXT NOT NULL, detail TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""
