"""L3 Execution Engine — data types: ActionRequest, ActionResult, ToolDef, ConfirmInfo, etc.

Design: docs/design/概要设计/L3-安全执行引擎.md §3
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any, Literal

from src.common.session_key import SessionKey
from src.common.enums import L3ErrorCode


# ═══════════════════════════════════════════════════════════════════
# Confirmation
# ═══════════════════════════════════════════════════════════════════


@dataclass
class ConfirmationToken:
    """Token issued by L3 during HITL, validated on re-execute."""

    action_id: str
    issued_at: float
    expires_at: float  # Default: issued_at + 300s
    session_key: SessionKey  # Anti-cross-session forgery


@dataclass
class ConfirmInfo:
    """L3 → L2 confirmation context. Filled when ActionResult.status == 'confirm_required'."""

    action_description: str
    danger_level: str  # "medium" | "high"
    confirmation_token: ConfirmationToken
    affected_paths: list[str] = field(default_factory=list)
    tool_name: str = ""
    estimated_impact: str | None = None


# ═══════════════════════════════════════════════════════════════════
# Execution Audit
# ═══════════════════════════════════════════════════════════════════


@dataclass
class ExecutionAudit:
    """L3 execution audit record — fed to L4.write_audit_log()."""

    agent_id: str
    session_key: SessionKey
    tool_name: str
    backend: Literal["mcp", "shell", "python"]
    exit_code: int
    duration_ms: int
    timestamp: float
    stdout_preview: str | None = None
    stderr_preview: str | None = None
    workspace_path: str | None = None


# ═══════════════════════════════════════════════════════════════════
# File precondition (OCC)
# ═══════════════════════════════════════════════════════════════════


@dataclass
class FilePrecondition:
    """OCC precondition — PlanAgent declares expected file state before write."""

    path: str  # Relative to workspace_path
    expected_version: int | None = None
    expected_hash: str | None = None  # SHA-256 truncated to 16 chars


# ═══════════════════════════════════════════════════════════════════
# ActionRequest
# ═══════════════════════════════════════════════════════════════════


@dataclass
class ActionRequest:
    """L2 PlanAgent → L3 execution request."""

    action_id: str  # UUID
    backend: Literal["mcp", "shell", "python"]

    # MCP mode
    mcp_server: str | None = None
    mcp_tool: str | None = None

    # Shell mode
    shell_command: str | None = None  # Free mode
    shell_tool: str | None = None  # Pre-registered tool mode

    # Python mode
    python_code: str | None = None  # Free mode
    python_function: str | None = None  # Pre-registered function

    # General
    params: dict = field(default_factory=dict)
    timeout: float = 30.0
    trace_id: str = ""  # Cross-layer tracing UUID

    # Confirmation token (filled by L2 after HITL)
    confirmation: ConfirmationToken | None = None

    # Resource consistency
    agent_id: str = ""  # Required: workspace routing and permission
    preconditions: list[FilePrecondition] | None = None
    declare_watch: list[str] | None = None  # v2 reserved, v1 = None


# ═══════════════════════════════════════════════════════════════════
# ActionResult
# ═══════════════════════════════════════════════════════════════════


@dataclass
class ActionResult:
    """L3 → L2 execution result."""

    action_id: str
    status: Literal[
        "success",
        "failure",
        "cancelled",
        "timeout",
        "confirm_required",
        "precondition_failed",
        "snapshot_stale",
        "denied",
    ]
    result: Any = None
    error: str | None = None
    error_code: L3ErrorCode | None = None
    confirm_info: ConfirmInfo | None = None
    execution_audit: ExecutionAudit | None = None


# ═══════════════════════════════════════════════════════════════════
# ToolDef
# ═══════════════════════════════════════════════════════════════════


@dataclass
class ToolDef:
    """Tool definition in L3 ToolRegistry."""

    name: str  # Globally unique: "{server}.{tool}" or "{tool}"
    description: str
    backend: Literal["mcp", "shell", "python"]
    mcp_server: str | None = None
    parameters: dict = field(default_factory=dict)  # JSON Schema
    danger_level: str = "medium"  # "denied" | "none" | "low" | "medium" | "high"
    skip_confirm: bool = False


# ═══════════════════════════════════════════════════════════════════
# FileReadResult (L3 internal)
# ═══════════════════════════════════════════════════════════════════


@dataclass
class FileReadResult:
    """L3 internal file read result — for OCC read-set tracking."""

    content: str
    path: str
    version: int
    content_hash: str
