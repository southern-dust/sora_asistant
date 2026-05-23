"""L3 — Security Execution Engine.

Three backends (MCP/Shell/Python), ToolRegistry, SafetyInterceptor.
v1: Shell backend active, MCP/Python stubbed.
"""

from .engine import ExecutionEngine
from .registry import ToolRegistry, SafetyInterceptor
from .types import (
    ActionRequest,
    ActionResult,
    ConfirmInfo,
    ConfirmationToken,
    ExecutionAudit,
    FilePrecondition,
    FileReadResult,
    ToolDef,
)

__all__ = [
    "ExecutionEngine",
    "ToolRegistry",
    "SafetyInterceptor",
    "ActionRequest",
    "ActionResult",
    "ConfirmInfo",
    "ConfirmationToken",
    "ExecutionAudit",
    "FilePrecondition",
    "FileReadResult",
    "ToolDef",
]
