"""L4 — Memory Management.

In-memory M0-M3 memory service. v1: no vector DB, keyword search only.
"""

from .service import (
    MemoryService,
    AuditEntry,
    EntityMention,
    DreamSummary,
    ExtractedFact,
    DreamContext,
)

__all__ = [
    "MemoryService",
    "AuditEntry",
    "EntityMention",
    "DreamSummary",
    "ExtractedFact",
    "DreamContext",
]
