"""Common types shared across all layers of Sora Assistant.

This module defines foundational types referenced by L0–L6:
- SessionKey: 6-field composite session identifier
- Enums: AgentType, AgentStatus, TaskStatus, TaskType, ErrorCode enums
- Base dataclasses: AgentNode, MemoryFragment, StandardMessage, etc.
"""

from .session_key import SessionKey
from .enums import (
    AgentType,
    AgentStatus,
    TaskStatus,
    TaskType,
    L0ErrorCode,
    L2ErrorCode,
    L3ErrorCode,
    L4ErrorCode,
)
from .models import (
    AgentNode,
    MemoryFragment,
    StandardMessage,
    Attachment,
    SendResult,
    Target,
    MessageContent,
)

__all__ = [
    "SessionKey",
    "AgentType",
    "AgentStatus",
    "TaskStatus",
    "TaskType",
    "L0ErrorCode",
    "L2ErrorCode",
    "L3ErrorCode",
    "L4ErrorCode",
    "AgentNode",
    "MemoryFragment",
    "StandardMessage",
    "Attachment",
    "SendResult",
    "Target",
    "MessageContent",
]
