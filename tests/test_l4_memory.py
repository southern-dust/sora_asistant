"""Tests for L4 Memory Management — M0 short-term, audit log, user preferences.

Based on: docs/design/概要设计/L4-记忆管理.md
Detailed: docs/design/detailed/L4.detailed.md
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from src.common.session_key import SessionKey
from src.common.models import MemoryFragment


def _make_sk(room_id: str = "123") -> SessionKey:
    return SessionKey(
        adapter_name="telegram",
        room_id=room_id,
        sub_room=None,
        user_id=room_id,
        role_id="work_assistant",
        type="direct",
    )


def _make_fragment(fragment_id: str, content: str, author_id: str = "user_1") -> MemoryFragment:
    return MemoryFragment(
        fragment_id=fragment_id,
        author_id=author_id,
        session_key=_make_sk(),
        content=content,
        timestamp=datetime.now(timezone.utc),
    )


# ═══════════════════════════════════════════════════════════════════
# Fixtures
# ═══════════════════════════════════════════════════════════════════


@pytest.fixture
def mem_service():
    from src.l4_memory.service import MemoryService

    return MemoryService()


@pytest.fixture
def sk():
    return _make_sk()


# ═══════════════════════════════════════════════════════════════════
# Short-term memory (M0)
# ═══════════════════════════════════════════════════════════════════


class TestShortTermMemory:
    """M0: save_short_term / get_working_memory."""

    async def test_save_and_get_working_memory(self, mem_service, sk):
        f1 = _make_fragment("f1", "Hello")
        f2 = _make_fragment("f2", "World")
        await mem_service.save_short_term(sk, [f1, f2])

        result = await mem_service.get_working_memory(sk)
        assert len(result) == 2
        assert result[0].content == "Hello"
        assert result[1].content == "World"

    async def test_get_working_memory_empty(self, mem_service, sk):
        result = await mem_service.get_working_memory(sk)
        assert result == []

    async def test_get_working_memory_respects_limit(self, mem_service, sk):
        fragments = [_make_fragment(f"f{i}", f"msg_{i}") for i in range(30)]
        await mem_service.save_short_term(sk, fragments)

        result = await mem_service.get_working_memory(sk, limit=10)
        assert len(result) == 10

    async def test_m0_cap_20_fifo(self, mem_service, sk):
        """M0 cap is 20 messages. When exceeding, oldest are dropped (FIFO)."""
        fragments = [_make_fragment(f"f{i}", f"msg_{i}") for i in range(25)]
        await mem_service.save_short_term(sk, fragments)

        result = await mem_service.get_working_memory(sk)
        assert len(result) <= 20
        # Oldest dropped — first should be f5 (0-4 dropped, 5..24 = 20)
        assert result[0].fragment_id in {f"f{i}" for i in range(5, 25)}

    async def test_session_isolation(self, mem_service):
        """Different session keys get different memory partitions."""
        sk1 = _make_sk(room_id="111")
        sk2 = _make_sk(room_id="222")

        await mem_service.save_short_term(sk1, [_make_fragment("a1", "alpha")])
        await mem_service.save_short_term(sk2, [_make_fragment("b1", "beta")])

        r1 = await mem_service.get_working_memory(sk1)
        r2 = await mem_service.get_working_memory(sk2)

        assert len(r1) == 1
        assert len(r2) == 1
        assert r1[0].content == "alpha"
        assert r2[0].content == "beta"


# ═══════════════════════════════════════════════════════════════════
# Audit log
# ═══════════════════════════════════════════════════════════════════


class TestAuditLog:
    """write_audit_log — L3 execution records."""

    async def test_write_audit_log(self, mem_service, sk):
        from src.l4_memory.service import AuditEntry

        entry = AuditEntry(
            id="audit-001",
            timestamp=datetime.now(timezone.utc).timestamp(),
            layer="L3",
            agent_id="plan:abc:t1",
            session_key=sk,
            action_type="tool_execute",
            tool_name="file_read_with_hash",
            target_path="/ws/test.txt",
            outcome="success",
        )
        await mem_service.write_audit_log(entry)

        # Audit logs are stored internally
        logs = mem_service._audit_logs
        assert len(logs) == 1
        assert logs[0].action_type == "tool_execute"
        assert logs[0].outcome == "success"

    async def test_multiple_audit_entries(self, mem_service, sk):
        from src.l4_memory.service import AuditEntry

        for i in range(5):
            await mem_service.write_audit_log(
                AuditEntry(
                    id=f"audit-{i}",
                    timestamp=datetime.now(timezone.utc).timestamp(),
                    layer="L3",
                    agent_id=f"agent_{i}",
                    session_key=sk,
                    action_type="tool_execute",
                    outcome="success",
                )
            )
        assert len(mem_service._audit_logs) == 5


# ═══════════════════════════════════════════════════════════════════
# User preferences (M2)
# ═══════════════════════════════════════════════════════════════════


class TestUserPreferences:
    """M2: get_user_preference / set_user_preference."""

    async def test_set_and_get_preference(self, mem_service, sk):
        await mem_service.set_user_preference(sk, "quick_cancel_mode", True)
        result = await mem_service.get_user_preference(sk, "quick_cancel_mode")
        assert result is True

    async def test_get_preference_default(self, mem_service, sk):
        result = await mem_service.get_user_preference(sk, "quick_cancel_mode", False)
        assert result is False

    async def test_get_preference_none_default(self, mem_service, sk):
        result = await mem_service.get_user_preference(sk, "theme", None)
        assert result is None

    async def test_preference_isolation(self, mem_service):
        sk1 = _make_sk(room_id="111")
        sk2 = _make_sk(room_id="222")

        await mem_service.set_user_preference(sk1, "theme", "dark")
        await mem_service.set_user_preference(sk2, "theme", "light")

        assert await mem_service.get_user_preference(sk1, "theme") == "dark"
        assert await mem_service.get_user_preference(sk2, "theme") == "light"

    async def test_overwrite_preference(self, mem_service, sk):
        await mem_service.set_user_preference(sk, "language", "en")
        await mem_service.set_user_preference(sk, "language", "zh")
        assert await mem_service.get_user_preference(sk, "language") == "zh"


# ═══════════════════════════════════════════════════════════════════
# Long-term search (M2)
# ═══════════════════════════════════════════════════════════════════


class TestLongTermSearch:
    """search_long_term — keyword match against M2 facts."""

    async def test_search_long_term_basic(self, mem_service, sk):
        # Save some fragments as long-term facts
        from src.l4_memory.service import ExtractedFact

        mem_service._long_term_facts[sk.to_key()] = [
            ExtractedFact(
                fact_id="fact-1",
                fact_type="preference",
                subject="user",
                predicate="likes",
                object="window seat",
                confidence=0.9,
            ),
            ExtractedFact(
                fact_id="fact-2",
                fact_type="decision",
                subject="user",
                predicate="chose",
                object="flight CA1234",
                confidence=1.0,
            ),
        ]

        result = await mem_service.search_long_term("window", sk, top_k=5)
        assert len(result) >= 1
        assert any("window" in f.content.lower() for f in result)

    async def test_search_long_term_no_match(self, mem_service, sk):
        result = await mem_service.search_long_term("nonexistent_query", sk)
        assert result == []


# ═══════════════════════════════════════════════════════════════════
# DreamContext
# ═══════════════════════════════════════════════════════════════════


class TestDreamContext:
    """get_dream_context — returns DreamContext with summaries and facts."""

    async def test_get_dream_context_empty(self, mem_service, sk):
        ctx = await mem_service.get_dream_context(sk)
        assert ctx is not None
        assert ctx.recent_epochs == []
        assert ctx.relevant_facts == []
        assert ctx.last_session_summary is None

    async def test_get_dream_context_with_data(self, mem_service, sk):
        from src.l4_memory.service import DreamSummary, ExtractedFact

        # Add dream summaries
        mem_service._dream_summaries[sk.to_key()] = [
            DreamSummary(
                dream_id="d1",
                summary_text="User searched flights from Beijing to Shanghai",
                topic_tags=["travel", "flights"],
                entities=[],
                key_decisions=["Chose morning flight"],
                preferences_stated=["Window seat preference"],
                compression_level="structural",
            ),
        ]
        # Add facts
        mem_service._long_term_facts[sk.to_key()] = [
            ExtractedFact(
                fact_id="f1",
                fact_type="preference",
                subject="user",
                predicate="prefers",
                object="window seat",
                confidence=0.9,
            ),
        ]

        ctx = await mem_service.get_dream_context(sk)
        assert len(ctx.recent_epochs) == 1
        assert ctx.recent_epochs[0].summary_text.startswith("User searched")
        assert len(ctx.relevant_facts) == 1


# ═══════════════════════════════════════════════════════════════════
# Error handling / edge cases
# ═══════════════════════════════════════════════════════════════════


class TestEdgeCases:
    """Edge case behaviors for L4 Memory."""

    async def test_save_empty_fragments(self, mem_service, sk):
        await mem_service.save_short_term(sk, [])
        result = await mem_service.get_working_memory(sk)
        assert result == []

    async def test_concurrent_sessions_independent(self, mem_service):
        sk1 = _make_sk("111")
        sk2 = _make_sk("222")
        sk3 = _make_sk("333")

        await mem_service.save_short_term(sk1, [_make_fragment("a", "A")])
        await mem_service.save_short_term(sk3, [_make_fragment("c", "C")])

        r1 = await mem_service.get_working_memory(sk1)
        r2 = await mem_service.get_working_memory(sk2)
        r3 = await mem_service.get_working_memory(sk3)

        assert len(r1) == 1
        assert len(r2) == 0  # never written
        assert len(r3) == 1

    async def test_search_long_term_returns_fragments(self, mem_service, sk):
        from src.l4_memory.service import ExtractedFact

        mem_service._long_term_facts[sk.to_key()] = [
            ExtractedFact("f1", "preference", "user", "likes", "coffee", 0.8),
            ExtractedFact("f2", "preference", "user", "likes", "tea", 0.7),
        ]
        result = await mem_service.search_long_term("coffee", sk)
        assert len(result) == 1
