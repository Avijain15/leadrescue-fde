"""Application configuration. All environment-specific values live here.

No secrets are needed for the local demo. In a real deployment the WhatsApp
API token, database URL and auth settings would be read from environment
variables in this module — never hardcoded anywhere else.
"""

from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = Path(__file__).resolve().parent / "static"

# SQLite file for the local deployment. Override with LEADRESCUE_DB_PATH.
DEFAULT_DB_PATH = Path(
    os.environ.get("LEADRESCUE_DB_PATH", PROJECT_ROOT / "data" / "leadrescue.db")
)

HOST = os.environ.get("LEADRESCUE_HOST", "127.0.0.1")
PORT = int(os.environ.get("LEADRESCUE_PORT", "8766"))
