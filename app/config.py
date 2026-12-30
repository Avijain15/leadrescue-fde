"""Application configuration. All environment-specific values live here.

No secrets are needed for the local demo. In a real deployment the WhatsApp
API token, database URL and auth settings would be read from environment
variables in this module — never hardcoded anywhere else.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = Path(__file__).resolve().parent / "static"

# SQLite file for the local deployment. Override with LEADRESCUE_DB_PATH.
DEFAULT_DB_PATH = Path(
    os.environ.get("LEADRESCUE_DB_PATH", PROJECT_ROOT / "data" / "leadrescue.db")
)

HOST = os.environ.get("LEADRESCUE_HOST", "127.0.0.1")
PORT = int(os.environ.get("LEADRESCUE_PORT", "8766"))


# ---------------------------------------------------------------------------
# LLM planner configuration.
#
# The planner talks to any OpenAI-compatible chat-completions endpoint.
# Resolution order (first match wins):
#   1. LLM_API_KEY + LLM_BASE_URL + LLM_MODEL   (generic / Groq / Ollama / ...)
#   2. GEMINI_API_KEY                            (Gemini OpenAI-compatible API)
#   3. OPENAI_API_KEY                            (OpenAI)
# With no key configured the agent uses the transparent rule planner, so the
# project always runs end to end. Keys are read from the environment only.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LLMSettings:
    api_key: str | None
    base_url: str
    model: str
    provider: str
    timeout_s: float = 30.0
    fallback_to_rules: bool = True
    default_planner: str = "auto"  # auto | llm | rules

    @property
    def configured(self) -> bool:
        return bool(self.api_key)


def llm_settings(env: dict[str, str] | None = None) -> LLMSettings:
    """Resolve LLM settings from the environment (injectable for tests)."""
    env = os.environ if env is None else env
    fallback = env.get("LLM_FALLBACK_TO_RULES", "true").lower() not in {
        "false",
        "0",
        "no",
    }
    common = {
        "timeout_s": float(env.get("LLM_TIMEOUT_S", "30")),
        "fallback_to_rules": fallback,
        "default_planner": env.get("LEADRESCUE_PLANNER", "auto").lower(),
    }
    if env.get("LLM_API_KEY"):
        return LLMSettings(
            api_key=env["LLM_API_KEY"],
            base_url=env.get("LLM_BASE_URL", "https://api.openai.com/v1"),
            model=env.get("LLM_MODEL", "gpt-4o-mini"),
            provider=env.get("LLM_PROVIDER", "openai-compatible"),
            **common,
        )
    if env.get("GEMINI_API_KEY"):
        return LLMSettings(
            api_key=env["GEMINI_API_KEY"],
            base_url=env.get(
                "GEMINI_BASE_URL",
                "https://generativelanguage.googleapis.com/v1beta/openai",
            ),
            model=env.get("GEMINI_MODEL", "gemini-2.5-flash"),
            provider="gemini",
            **common,
        )
    if env.get("OPENAI_API_KEY"):
        return LLMSettings(
            api_key=env["OPENAI_API_KEY"],
            base_url=env.get("OPENAI_BASE_URL", "https://api.openai.com/v1"),
            model=env.get("OPENAI_MODEL", "gpt-4o-mini"),
            provider="openai",
            **common,
        )
    return LLMSettings(api_key=None, base_url="", model="", provider="none", **common)
