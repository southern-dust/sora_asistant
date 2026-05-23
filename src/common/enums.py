"""Enumerations shared across all layers of Sora Assistant.

All type/status fields MUST use Python Enum, never bare str (P15).
"""

from __future__ import annotations

from enum import Enum


# ═══════════════════════════════════════════════════════════════════
# L0: Agent type and simplified status
# ═══════════════════════════════════════════════════════════════════


class AgentType(Enum):
    """Agent type — MAIN is tree root, PLAN/SUB are spawnable."""

    MAIN = "main"
    PLAN = "plan"
    SUB = "sub"


class AgentStatus(Enum):
    """L0 simplified agent status for cross-layer queries.

    Maps to L2 TaskStatus:
        ACTIVE      → PENDING / RUNNING / INTERRUPTING
        PAUSED      → PAUSED
        TERMINATED  → COMPLETED / CANCELLED / FAILED
    """

    ACTIVE = "active"
    PAUSED = "paused"
    TERMINATED = "terminated"


# ═══════════════════════════════════════════════════════════════════
# L2: Task status and task type
# ═══════════════════════════════════════════════════════════════════


class TaskStatus(Enum):
    """Agent-level task status (L2 internal, maintained by MainAgent).

    Note: PENDING/RUNNING/COMPLETED share names with L5 scheduler states
    but are semantically distinct — this is agent lifecycle, L5 is cron lifecycle.
    """

    PENDING = "pending"
    RUNNING = "running"
    INTERRUPTING = "interrupting"
    PAUSED = "paused"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"


class TaskType(str, Enum):
    """IA-classified task type. Values must match L6 task_regret_defaults keys."""

    TASK_SEARCH = "search"
    TASK_CODE_GENERATION = "code_generation"
    TASK_FILE_OPERATION = "file_operation"
    TASK_EXTERNAL_API = "external_api"
    TASK_PAYMENT = "payment"
    TASK_SHELL_FREE_MODE = "shell_free_mode"
    TASK_PYTHON_FREE_MODE = "python_free_mode"


# ═══════════════════════════════════════════════════════════════════
# Error codes — naming rule: L{layer}_{module}_{error_name}
# ═══════════════════════════════════════════════════════════════════


class L0ErrorCode(str, Enum):
    """L0 Registry error codes."""

    AGENT_NOT_FOUND = "L0_REG_AGENT_NOT_FOUND"
    ALREADY_EXISTS = "L0_REG_ALREADY_EXISTS"
    INVALID_AGENT_TYPE = "L0_REG_INVALID_AGENT_TYPE"
    STATUS_TRANSITION_DENIED = "L0_REG_STATUS_TRANSITION_DENIED"
    IPC_TIMEOUT = "L0_IPC_TIMEOUT"
    IPC_CONNECTION_LOST = "L0_IPC_CONNECTION_LOST"


class L2ErrorCode(str, Enum):
    """L2 Agent/Session error codes (v1 all AGENT class, omit module prefix)."""

    AGENT_DEPTH_EXCEEDED = "L2_DEPTH_EXCEEDED"
    CONFIRM_TIMEOUT = "L2_CONFIRM_TIMEOUT"
    TASK_CANCEL_FAILED = "L2_TASK_CANCEL_FAILED"
    RESUME_STATE_CORRUPT = "L2_RESUME_STATE_CORRUPT"
    IA_CLASSIFICATION_FAILED = "L2_IA_CLASSIFICATION_FAILED"
    SESSION_NOT_FOUND = "L2_SESSION_NOT_FOUND"


class L3ErrorCode(str, Enum):
    """L3 Execution error codes."""

    EXEC_TIMEOUT = "L3_EXEC_TIMEOUT"
    EXEC_FAILED = "L3_EXEC_FAILED"
    SANDBOX_UNAVAILABLE = "L3_EXEC_SANDBOX_UNAVAILABLE"
    AGENT_BUSY = "L3_EXEC_AGENT_BUSY"
    PERM_DENIED = "L3_PERM_DENIED"
    WORKSPACE_NOT_FOUND = "L3_PERM_WORKSPACE_NOT_FOUND"
    CONFIRMATION_EXPIRED = "L3_PERM_CONFIRMATION_EXPIRED"
    TOOL_NOT_FOUND = "L3_PERM_TOOL_NOT_FOUND"


class L4ErrorCode(str, Enum):
    """L4 Memory error codes (v1 all MEM class, omit module prefix)."""

    MEMORY_WRITE_FAILED = "L4_WRITE_FAILED"
    RAG_TIMEOUT = "L4_RAG_TIMEOUT"
    EMBEDDING_FAILED = "L4_EMBEDDING_FAILED"
    COMPACT_FAILED = "L4_COMPACT_FAILED"
    DREAMING_FAILED = "L4_DREAMING_FAILED"
