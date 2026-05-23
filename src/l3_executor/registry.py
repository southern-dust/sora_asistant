"""L3 Execution Engine — ToolRegistry with 11 built-in tools and safety interceptor.

Design: docs/design/概要设计/L3-安全执行引擎.md §5
"""

from __future__ import annotations

import logging
from typing import Literal

from .types import ToolDef

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════
# 11 Built-in tools (per §5.3)
# ═══════════════════════════════════════════════════════════════════

BUILTIN_TOOLS: list[dict] = [
    {
        "name": "file_read_with_hash",
        "description": "Read file content with SHA-256 hash anchoring. Read-only, no side effects.",
        "backend": "shell",
        "danger_level": "low",
        "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
        "skip_confirm": False,
    },
    {
        "name": "file_edit",
        "description": "Hash-anchored file edit. Modifies file content, first use requires confirmation.",
        "backend": "shell",
        "danger_level": "medium",
        "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "old_string": {"type": "string"}, "new_string": {"type": "string"}}, "required": ["path"]},
        "skip_confirm": False,
    },
    {
        "name": "file_write",
        "description": "Full file overwrite. Requires confirmation each time.",
        "backend": "shell",
        "danger_level": "high",
        "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]},
        "skip_confirm": False,
    },
    {
        "name": "file_append",
        "description": "Append content to file. Lower risk than full overwrite.",
        "backend": "shell",
        "danger_level": "medium",
        "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]},
        "skip_confirm": False,
    },
    {
        "name": "grep_search",
        "description": "Search file contents using regex patterns.",
        "backend": "shell",
        "danger_level": "low",
        "parameters": {"type": "object", "properties": {"pattern": {"type": "string"}, "path": {"type": "string"}}, "required": ["pattern"]},
        "skip_confirm": False,
    },
    {
        "name": "glob_list",
        "description": "List files matching a glob pattern. No content exposure.",
        "backend": "shell",
        "danger_level": "none",
        "parameters": {"type": "object", "properties": {"pattern": {"type": "string"}}, "required": ["pattern"]},
        "skip_confirm": True,
    },
    {
        "name": "file_delete",
        "description": "Delete a file. Irreversible, requires confirmation each time.",
        "backend": "shell",
        "danger_level": "high",
        "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
        "skip_confirm": False,
    },
    {
        "name": "file_move",
        "description": "Move or rename a file. Data not lost, first use requires confirmation.",
        "backend": "shell",
        "danger_level": "medium",
        "parameters": {"type": "object", "properties": {"source": {"type": "string"}, "dest": {"type": "string"}}, "required": ["source", "dest"]},
        "skip_confirm": False,
    },
    {
        "name": "mkdir",
        "description": "Create a directory. Low risk for non-sensitive paths.",
        "backend": "shell",
        "danger_level": "low",
        "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
        "skip_confirm": False,
    },
    {
        "name": "file_stat",
        "description": "Get file metadata (size, mtime). No content exposure.",
        "backend": "shell",
        "danger_level": "none",
        "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
        "skip_confirm": True,
    },
    {
        "name": "tree_list",
        "description": "List directory tree structure. Only path names exposed.",
        "backend": "shell",
        "danger_level": "none",
        "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
        "skip_confirm": True,
    },
]

VALID_DANGER_LEVELS = {"denied", "none", "low", "medium", "high"}


# ═══════════════════════════════════════════════════════════════════
# ToolRegistry
# ═══════════════════════════════════════════════════════════════════


class ToolRegistry:
    """Registry of all available L3 tools (MCP discovered + Shell built-in + Python built-in).

    v1: Shell built-in tools pre-registered at init. MCP/Python backends stubbed.
    """

    def __init__(self) -> None:
        self._tools: dict[str, ToolDef] = {}
        self._register_builtins()

    def _register_builtins(self) -> None:
        """Register the 11 built-in shell tools."""
        for raw in BUILTIN_TOOLS:
            tool = ToolDef(
                name=raw["name"],
                description=raw["description"],
                backend=raw["backend"],  # type: ignore[arg-type]
                parameters=raw["parameters"],
                danger_level=raw["danger_level"],
                skip_confirm=raw.get("skip_confirm", False),
            )
            self._tools[tool.name] = tool

    def register(self, tool: ToolDef) -> None:
        """Register a new tool (e.g., MCP discovered)."""
        self._tools[tool.name] = tool

    def find(self, name: str) -> ToolDef | None:
        """Find a tool by name."""
        return self._tools.get(name)

    def filter_by_backend(self, backend: str) -> list[ToolDef]:
        """Filter tools by backend type."""
        return [t for t in self._tools.values() if t.backend == backend]

    def list_all(self) -> list[ToolDef]:
        """List all registered tools."""
        return list(self._tools.values())

    def to_provider_format(
        self, provider: str = "openai", skip_denied: bool = True
    ) -> list[dict]:
        """Convert tools to LLM provider function-calling format."""
        result = []
        for tool in self._tools.values():
            if skip_denied and tool.danger_level == "denied":
                continue
            result.append({
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.parameters,
                },
            })
        return result

    def get_danger_level(self, tool_name: str) -> str | None:
        """Get danger level for a tool."""
        tool = self._tools.get(tool_name)
        return tool.danger_level if tool else None

    def is_denied(self, tool_name: str) -> bool:
        """Check if a tool is globally denied."""
        tool = self._tools.get(tool_name)
        return tool is not None and tool.danger_level == "denied"

    def needs_confirmation(self, tool_name: str) -> bool:
        """Check if a tool requires HITL confirmation.

        Rules:
          - denied → never exposed (pre-filtered)
          - none/low → no confirmation
          - medium → first time requires confirmation
          - high → every time requires confirmation
        """
        tool = self._tools.get(tool_name)
        if tool is None:
            return False
        if tool.skip_confirm:
            return False
        return tool.danger_level in ("medium", "high")


# ═══════════════════════════════════════════════════════════════════
# SafetyInterceptor
# ═══════════════════════════════════════════════════════════════════


class SafetyInterceptor:
    """Validates ActionRequests before execution.

    Checks: tool existence, danger level, workspace permissions, param safety.
    """

    def __init__(self, tool_registry: ToolRegistry) -> None:
        self._tool_registry = tool_registry

    def validate_tool(self, tool_name: str | None) -> str | None:
        """Validate that tool exists and is not denied. Returns error message or None."""
        if not tool_name:
            return "No tool specified in request"

        tool = self._tool_registry.find(tool_name)
        if tool is None:
            return f"Tool '{tool_name}' not found in registry"

        if tool.danger_level == "denied":
            return f"Tool '{tool_name}' is globally denied"

        return None

    def validate_path_in_workspace(
        self,
        target_path: str,
        workspace_path: str,
    ) -> bool:
        """Check if target_path is within the agent's workspace."""
        from pathlib import Path

        try:
            wp = Path(workspace_path).resolve()
            tp_abs = (wp / target_path).resolve()
            return str(tp_abs).startswith(str(wp))
        except (ValueError, OSError):
            return False

    def check_danger_level(
        self,
        tool_name: str,
        confirmation: "ConfirmationToken | None" = None,
    ) -> tuple[bool, str | None]:
        """Check if tool execution needs confirmation.

        Returns (needs_confirmation, reason).
        """
        tool = self._tool_registry.find(tool_name)
        if tool is None:
            return False, None

        if tool.danger_level in ("none", "low") or tool.skip_confirm:
            return False, None

        if tool.danger_level == "high":
            # Every time needs confirmation unless valid token present
            if confirmation is not None and _is_token_valid(confirmation):
                return False, None
            return True, f"Tool '{tool_name}' (danger_level=high) requires confirmation"

        if tool.danger_level == "medium":
            # First time needs confirmation
            if confirmation is not None and _is_token_valid(confirmation):
                return False, None
            return True, f"Tool '{tool_name}' (danger_level=medium) requires first-time confirmation"

        return False, None


def _is_token_valid(token: "ConfirmationToken") -> bool:
    """Check if confirmation token is still valid (not expired)."""
    import time

    return token.expires_at > time.time()
