"""Database connection, initialisation and the audit-log writer.

ELI5: This is the filing cabinet and the CCTV recorder. Every other module
opens the cabinet through connect(), and every important event is written
to the audit log through audit() so "why did the agent do that?" always
has an answer.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.config import DEFAULT_DB_PATH
from app.data.schema import CLEAN_SCHEMA, LEGACY_SCHEMA, OPS_SCHEMA
from app.data.seed import LEGACY_INTERACTIONS, LEGACY_LEADS, LEGACY_VISITS

# Children before parents, or foreign keys block the drop on reset.
_ALL_TABLES = (
    "approvals",
    "agent_runs",
    "lead_projects",
    "site_visits",
    "interactions",
    "leads",
    "projects",
    "legacy_leads",
    "legacy_site_visits",
    "legacy_interactions",
    "quarantine",
    "merge_review",
    "review_decisions",
    "migration_runs",
    "message_log",
    "internal_notes",
    "audit_log",
)


def now() -> str:
    """Current UTC time as an ISO-8601 string (seconds precision)."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def connect(db_path: str | Path) -> sqlite3.Connection:
    """Open a SQLite connection with row access by column name + FK checks."""
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def audit(
    conn: sqlite3.Connection,
    event: str,
    detail: dict[str, Any],
    run_id: int | None = None,
) -> None:
    """Append one event to the audit trail. Never updates, never deletes."""
    conn.execute(
        "INSERT INTO audit_log (run_id, event, detail, created_at) VALUES (?,?,?,?)",
        (run_id, event, json.dumps(detail), now()),
    )


def init_db(db_path: str | Path = DEFAULT_DB_PATH, reset: bool = False) -> None:
    """Create tables if needed and seed the legacy CRM once.

    With reset=True, drops everything and restores the original legacy mess
    so the demo can be walked again from Phase 1.
    """
    with connect(db_path) as conn:
        if reset:
            for table in _ALL_TABLES:
                conn.execute(f"DROP TABLE IF EXISTS {table}")
            conn.execute("DROP INDEX IF EXISTS one_qualified_per_phone")
        conn.executescript(LEGACY_SCHEMA)
        conn.executescript(CLEAN_SCHEMA)
        conn.executescript(OPS_SCHEMA)
        if conn.execute("SELECT COUNT(*) FROM legacy_leads").fetchone()[0] == 0:
            conn.executemany(
                "INSERT INTO legacy_leads VALUES (?,?,?,?,?,?,?,?,?,?,?)", LEGACY_LEADS
            )
            conn.executemany(
                "INSERT INTO legacy_site_visits VALUES (?,?,?,?,?)", LEGACY_VISITS
            )
            conn.executemany(
                "INSERT INTO legacy_interactions VALUES (?,?,?,?,?)",
                LEGACY_INTERACTIONS,
            )
