"""MCP client: the agent talks to the clean CRM as a separate program.

Same pattern as Project 1 (RefundDesk): JSON-RPC over stdio, the way local
MCP hosts run servers. The agent imports no business logic directly.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

from mcp import Client, StdioServerParameters

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _server_params(db_path: str | Path) -> StdioServerParameters:
    env = {
        "LEADRESCUE_DB_PATH": str(db_path),
        "PYTHONPATH": str(PROJECT_ROOT),
        "PATH": os.environ.get("PATH", ""),
    }
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "app.mcp.server"],
        env=env,
        cwd=str(PROJECT_ROOT),
    )


async def list_mcp_tools(db_path: str | Path) -> list[dict[str, Any]]:
    async with Client(_server_params(db_path)) as client:
        result = await client.list_tools()
        return [
            {
                "name": t.name,
                "description": t.description,
                "input_schema": t.input_schema,
            }
            for t in result.tools
        ]


async def call_mcp_tool(
    db_path: str | Path, tool_name: str, arguments: dict[str, Any]
) -> dict[str, Any]:
    async with Client(_server_params(db_path)) as client:
        result = await client.call_tool(tool_name, arguments)
        if result.is_error:
            message = "".join(getattr(b, "text", "") for b in result.content)
            raise RuntimeError(message or f"MCP tool {tool_name} failed")
        if result.structured_content is None:
            raise RuntimeError(f"MCP tool {tool_name} returned no structured content")
        return dict(result.structured_content)
