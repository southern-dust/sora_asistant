"""L4 Memory Management — in-memory M0-M3 with audit logging and user preferences.

Design: docs/design/概要设计/L4-记忆管理.md
v1 scope: in-memory storage, basic DreamContext, no vector DB.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Any

from src.common.session_key import SessionKey
from src.common.models import MemoryFragment


# ═══════════════════════════════════════════════════════════════════
# L4 data types
# ═══════════════════════════════════════════════════════════════════


@dataclass
class AuditEntry:
    """L3 audit log entry — written by L3, stored in L4."""

    id: str
    timestamp: float
    layer: str  # "L3" (v1 sole source)
    agent_id: str
    session_key: SessionKey
    action_type: str  # "tool_execute" | "file_read" | "file_write" | ...
    tool_name: str | None = None
    target_path: str | None = None
    outcome: str = "success"  # "success" | "failure" | "denied"
    detail: str | None = None


@dataclass
class EntityMention:
    """Entity mention from Dreaming Stage 1."""

    name: str
    entity_type: str  # "location" | "person" | "date" | ...
    confidence: float = 1.0


@dataclass
class DreamSummary:
    """Compressed conversation epoch summary."""

    dream_id: str
    summary_text: str
    topic_tags: list[str] = field(default_factory=list)
    entities: list[EntityMention] = field(default_factory=list)
    key_decisions: list[str] = field(default_factory=list)
    preferences_stated: list[str] = field(default_factory=list)
    compression_level: str = "structural"  # "structural" | "semantic"


@dataclass
class ExtractedFact:
    """Long-term fact extracted from conversations."""

    fact_id: str
    fact_type: str  # "preference" | "decision" | "entity" | "habit" | ...
    subject: str
    predicate: str
    object: str
    confidence: float = 1.0
    supersedes: str | None = None
    superseded_by: str | None = None
    embedding: list[float] | None = None  # v2: vector embedding (384-dim)


@dataclass
class DreamContext:
    """Dreaming context injected into IA context (field ⑨)."""

    recent_epochs: list[DreamSummary] = field(default_factory=list)
    relevant_facts: list[ExtractedFact] = field(default_factory=list)
    last_session_summary: str | None = None
    cross_session_pending: list[str] = field(default_factory=list)


# ═══════════════════════════════════════════════════════════════════
# MemoryService
# ═══════════════════════════════════════════════════════════════════

M0_CAP = 20  # Maximum short-term memory fragments per session


class MemoryService:
    """In-memory memory service implementing the L4 MemoryService interface.

    v1 scope:
      - M0: in-memory deque per session, FIFO with cap=20
      - M1: in-memory DreamSummary list per session
      - M2: in-memory ExtractedFact list + user preferences dict per session
      - M3: not implemented (cold archive deferred to v2)
      - No vector DB (sqlite-vec deferred to v2)
      - search_long_term uses keyword matching
    """

    def __init__(self) -> None:
        # M0: short-term working memory — dict[session_key_str, deque[MemoryFragment]]
        self._short_term: dict[str, deque[MemoryFragment]] = {}

        # M1: dream summaries — dict[session_key_str, list[DreamSummary]]
        self._dream_summaries: dict[str, list[DreamSummary]] = {}

        # M2: long-term facts — dict[session_key_str, list[ExtractedFact]]
        self._long_term_facts: dict[str, list[ExtractedFact]] = {}

        # M2: user preferences — dict[session_key_str, dict[key, value]]
        self._user_preferences: dict[str, dict[str, Any]] = {}

        # Audit log — list[AuditEntry]
        self._audit_logs: list[AuditEntry] = []

    # ═══════════════════════════════════════════════════════════════
    # Short-term memory (M0)
    # ═══════════════════════════════════════════════════════════════

    async def save_short_term(
        self,
        session_key: SessionKey,
        fragments: list[MemoryFragment],
    ) -> None:
        """Save fragments to short-term memory. FIFO with M0_CAP limit."""
        sk_key = session_key.to_key()
        if sk_key not in self._short_term:
            self._short_term[sk_key] = deque(maxlen=M0_CAP)

        dq = self._short_term[sk_key]
        for frag in fragments:
            dq.append(frag)

    async def get_working_memory(
        self,
        session_key: SessionKey,
        limit: int = 50,
    ) -> list[MemoryFragment]:
        """Get working memory fragments for a session. Most recent first."""
        sk_key = session_key.to_key()
        dq = self._short_term.get(sk_key, deque())
        return list(dq)[-limit:]  # Most recent N

    # ═══════════════════════════════════════════════════════════════
    # Long-term search (M2)
    # ═══════════════════════════════════════════════════════════════

    async def search_long_term(
        self,
        query: str,
        session_key: SessionKey,
        top_k: int = 5,
    ) -> list[MemoryFragment]:
        """Search long-term facts by keyword match (v1: naive, no vector DB)."""
        sk_key = session_key.to_key()
        facts = self._long_term_facts.get(sk_key, [])

        query_lower = query.lower()
        matched: list[MemoryFragment] = []
        for fact in facts:
            # Match against subject, predicate, object
            text = f"{fact.subject} {fact.predicate} {fact.object}"
            if query_lower in text.lower():
                matched.append(
                    MemoryFragment(
                        fragment_id=fact.fact_id,
                        author_id="system",
                        session_key=session_key,
                        content=text,
                        timestamp=None,  # type: ignore[arg-type]
                        fragment_type="extracted_fact",
                    )
                )

        return matched[:top_k]

    # ═══════════════════════════════════════════════════════════════
    # Audit log
    # ═══════════════════════════════════════════════════════════════

    async def write_audit_log(self, entry: AuditEntry) -> None:
        """Write an audit log entry (called by L3)."""
        self._audit_logs.append(entry)

    # ═══════════════════════════════════════════════════════════════
    # User preferences (M2)
    # ═══════════════════════════════════════════════════════════════

    async def get_user_preference(
        self,
        session_key: SessionKey,
        key: str,
        default: Any = None,
    ) -> Any:
        """Read a user preference from M2. Returns default if not found."""
        sk_key = session_key.to_key()
        prefs = self._user_preferences.get(sk_key, {})
        return prefs.get(key, default)

    async def set_user_preference(
        self,
        session_key: SessionKey,
        key: str,
        value: Any,
    ) -> None:
        """Write a user preference to M2 (called only by MainAgent — memory gatekeeper)."""
        sk_key = session_key.to_key()
        if sk_key not in self._user_preferences:
            self._user_preferences[sk_key] = {}
        self._user_preferences[sk_key][key] = value

    # ═══════════════════════════════════════════════════════════════
    # Dream context (M1 + M2)
    # ═══════════════════════════════════════════════════════════════

    async def get_dream_context(
        self,
        session_key: SessionKey,
        query_hint: str | None = None,
    ) -> DreamContext:
        """Build DreamContext from M1 summaries and M2 facts."""
        sk_key = session_key.to_key()

        summaries = self._dream_summaries.get(sk_key, [])
        facts = self._long_term_facts.get(sk_key, [])

        # Most recent 3 epochs
        recent = summaries[-3:] if summaries else []

        # Relevant facts (up to 5)
        relevant = facts[:5] if facts else []

        # Last session summary
        last_summary = recent[-1].summary_text if recent else None

        return DreamContext(
            recent_epochs=recent,
            relevant_facts=relevant,
            last_session_summary=last_summary,
            cross_session_pending=[],
        )
