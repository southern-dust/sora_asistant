"""L2 Agent Orchestration — data types: IAContext, relations, confirmations, agents.

Design: docs/design/概要设计/L2-Agent编排中枢.md
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

from src.common.session_key import SessionKey
from src.common.enums import TaskStatus, TaskType, AgentStatus
from src.common.models import StandardMessage, MemoryFragment


# ═══════════════════════════════════════════════════════════════════
# Message relation types (9 kinds)
# ═══════════════════════════════════════════════════════════════════


class RelationType(str, Enum):
    """IA-classified message relationship — 9 semantic types."""

    RESUME = "resume"
    CONFIRM = "confirm"
    SEQUENTIAL = "sequential"
    PAUSE = "pause"
    CANCEL = "cancel"
    OVERRIDE = "override"
    MERGE = "merge"
    ADD_ON = "add_on"
    INDEPENDENT = "independent"


# ═══════════════════════════════════════════════════════════════════
# Confirmation types
# ═══════════════════════════════════════════════════════════════════


class ConfirmType(str, Enum):
    CONFIRM = "confirm"  # accept/reject
    CLARIFY = "clarify"  # answer needed


class ConfirmSource(str, Enum):
    CANCEL_RULE = "cancel_rule"
    PLANAGENT = "planagent"
    L3 = "l3"


class ConfirmStatus(str, Enum):
    PENDING = "pending"
    ANSWERED = "answered"
    EXPIRED = "expired"


@dataclass
class PendingConfirm:
    """Sliding window entry for pending confirmations."""

    seq: int
    task_id: str | None
    type: ConfirmType
    source: ConfirmSource
    question_text: str
    status: ConfirmStatus = ConfirmStatus.PENDING
    attempt_count: int = 0
    expires_at: datetime | None = None


# ═══════════════════════════════════════════════════════════════════
# IA Context types
# ═══════════════════════════════════════════════════════════════════


@dataclass
class UserMessage:
    """StandardMessage slim view for IA context."""

    message_id: str
    text: str | None
    user_id: str
    timestamp: float
    source: str = "user"  # "user" | "scheduled"
    attachments: list = field(default_factory=list)


@dataclass
class TaskSummary:
    """Active task summary for IA context."""

    task_id: str
    intent: str
    task_type: str | None = None
    status: str = "running"
    progress_note: str | None = None
    started_at: float = 0.0


@dataclass
class PausedTaskSummary:
    """Paused task summary for IA context."""

    task_id: str
    intent: str
    paused_reason: str = "user_pause"
    paused_at: float = 0.0
    progress_note: str | None = None


@dataclass
class Turn:
    """Recent conversation turn."""

    role: str  # "user" | "assistant"
    content: str
    timestamp: float = 0.0
    metadata: dict = field(default_factory=dict)


@dataclass
class IAHints:
    """Lightweight rule engine output → IA hints."""

    potential_cancel: bool | None = None
    potential_confirm: bool | None = None
    cancel_keywords_matched: list[str] = field(default_factory=list)
    adapter_hints: dict = field(default_factory=dict)
    memory_degraded: bool = False


@dataclass
class IAContext:
    """Complete context snapshot for IA invocation (9 modules)."""

    session_key: SessionKey
    pending_messages: list[UserMessage] = field(default_factory=list)
    active_tasks: list[TaskSummary] = field(default_factory=list)
    paused_tasks: list[PausedTaskSummary] = field(default_factory=list)
    previous_messages: list[UserMessage] = field(default_factory=list)
    system_last_said: str = ""
    recent_turns: list[Turn] = field(default_factory=list)
    hints: IAHints = field(default_factory=IAHints)
    pending_confirms: list[PendingConfirm] = field(default_factory=list)
    dream_context: object | None = None


# ═══════════════════════════════════════════════════════════════════
# IA output
# ═══════════════════════════════════════════════════════════════════


@dataclass
class RelationOutput:
    """Single IA relationship output."""

    type: RelationType
    target_task_ids: list[str] = field(default_factory=list)
    message_summary: str = ""
    confirm: dict | None = None  # {seq, action: accept|reject|answer}
    amendable: bool | None = None  # OVERRIDE only


@dataclass
class IAOutput:
    """IA analysis result."""

    reply: dict[str, str] = field(default_factory=dict)  # message_id → reply_text
    relationships: list[RelationOutput] = field(default_factory=list)
    task_type: str | None = None  # TaskType enum value


# ═══════════════════════════════════════════════════════════════════
# Agent base class
# ═══════════════════════════════════════════════════════════════════


@dataclass
class PausedTask:
    """Serialized paused task state for RESUME."""

    task_id: str
    agent_type: str  # "plan" | "sub"
    state_snapshot: dict = field(default_factory=dict)
    intent: str = ""
    paused_at: datetime | None = None
    paused_reason: str = "user_pause"


@dataclass
class Task:
    """Active task tracking entry."""

    task_id: str
    intent: str
    task_type: str | None = None
    status: TaskStatus = TaskStatus.RUNNING
    has_side_effects: bool = False
    regret_level: str = "none"
    started_at: float = 0.0


# ═══════════════════════════════════════════════════════════════════
# Session state
# ═══════════════════════════════════════════════════════════════════


class SessionState(str, Enum):
    """MainAgent session state — 6 states."""

    IDLE = "idle"
    WAITING_ANALYSIS = "waiting_analysis"
    WAITING_SUBTASK = "waiting_subtask"
    WAITING_CONFIRM = "waiting_confirm"
    INTERRUPTING = "interrupting"
    SUSPENDED = "suspended"


# ═══════════════════════════════════════════════════════════════════
# regret_level
# ═══════════════════════════════════════════════════════════════════


class RegretLevel(str, Enum):
    NONE = "none"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
