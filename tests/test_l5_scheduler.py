"""Tests for L5 Scheduled Task Scheduler — trigger mapping, target filtering, fan-out.

Based on: docs/design/概要设计/L5-定时任务调度.md
"""

from __future__ import annotations

import pytest

from src.common.session_key import SessionKey


def _make_sk(
    adapter_name: str = "telegram",
    room_id: str = "123",
    user_id: str | None = "123",
    role_id: str = "work_assistant",
    type_: str = "direct",
) -> SessionKey:
    return SessionKey(
        adapter_name=adapter_name,
        room_id=room_id,
        sub_room=None,
        user_id=user_id,
        role_id=role_id,
        type=type_,  # type: ignore[arg-type]
    )


# ═══════════════════════════════════════════════════════════════════
# ScheduledTaskTrigger.to_standard_message()
# ═══════════════════════════════════════════════════════════════════


class TestScheduledTaskTrigger:
    """ScheduledTaskTrigger → StandardMessage conversion."""

    def test_to_standard_message_basic(self):
        from src.l5_scheduler.manager import ScheduledTaskTrigger

        sk = _make_sk()
        trigger = ScheduledTaskTrigger(
            schedule_id="morning_greeting",
            trigger_reason="cron",
            trigger_time=1716300000.0,
            task_intent="早安播报",
            session_key=sk,
        )
        msg = trigger.to_standard_message()

        assert msg.source == "scheduled"
        assert msg.text == "早安播报"
        assert msg.adapter_name == "telegram"
        assert msg.room_id == "123"
        assert "sched_morning_greeting" in msg.message_id

    def test_to_standard_message_has_trace_id(self):
        from src.l5_scheduler.manager import ScheduledTaskTrigger

        sk = _make_sk()
        trigger = ScheduledTaskTrigger(
            schedule_id="test_sched",
            trigger_reason="manual",
            trigger_time=1000.0,
            task_intent="测试",
            session_key=sk,
        )
        msg = trigger.to_standard_message()
        assert msg.trace_id is not None
        assert len(msg.trace_id) > 0  # UUID

    def test_to_standard_message_group_chat(self):
        from src.l5_scheduler.manager import ScheduledTaskTrigger

        sk = _make_sk(user_id=None, type_="group")
        trigger = ScheduledTaskTrigger(
            schedule_id="sched_1",
            trigger_reason="cron",
            trigger_time=1000.0,
            task_intent="group check",
            session_key=sk,
        )
        msg = trigger.to_standard_message()
        # user_id is None in session_key → falls back to "scheduled"
        assert msg.user_id == "scheduled"


# ═══════════════════════════════════════════════════════════════════
# Target filtering
# ═══════════════════════════════════════════════════════════════════


class TestTargetFiltering:
    """filter_sessions_by_target — wildcard, user, session, role."""

    def test_star_matches_all(self):
        from src.l5_scheduler.manager import filter_sessions_by_target

        sessions = [
            _make_sk(user_id="a", room_id="1"),
            _make_sk(user_id="b", room_id="2"),
        ]
        result = filter_sessions_by_target(sessions, "*")
        assert len(result) == 2

    def test_user_filter_matches(self):
        from src.l5_scheduler.manager import filter_sessions_by_target

        sessions = [
            _make_sk(user_id="alice", room_id="1"),
            _make_sk(user_id="bob", room_id="2"),
        ]
        result = filter_sessions_by_target(sessions, "user:alice")
        assert len(result) == 1
        assert result[0].user_id == "alice"

    def test_user_filter_no_match(self):
        from src.l5_scheduler.manager import filter_sessions_by_target

        sessions = [_make_sk(user_id="alice")]
        result = filter_sessions_by_target(sessions, "user:eve")
        assert result == []

    def test_session_filter_exact(self):
        from src.l5_scheduler.manager import filter_sessions_by_target

        sk = _make_sk(room_id="target_room")
        sessions = [sk, _make_sk(room_id="other")]
        result = filter_sessions_by_target(sessions, f"session:{sk.to_key()}")
        assert len(result) == 1
        assert result[0].room_id == "target_room"

    def test_session_slash_filter(self):
        from src.l5_scheduler.manager import filter_sessions_by_target

        sk = _make_sk(room_id="slash_test")
        sessions = [sk]
        # session/ prefix with / separators
        target = f"session/{sk.to_key().replace(':', '/')}"
        result = filter_sessions_by_target(sessions, target)
        assert len(result) == 1

    def test_role_filter(self):
        from src.l5_scheduler.manager import filter_sessions_by_target

        sessions = [
            _make_sk(role_id="work_assistant", room_id="1"),
            _make_sk(role_id="personal_assistant", room_id="2"),
        ]
        result = filter_sessions_by_target(sessions, "role:work_assistant")
        assert len(result) == 1
        assert result[0].role_id == "work_assistant"

    def test_unknown_target_returns_empty(self):
        from src.l5_scheduler.manager import filter_sessions_by_target

        sessions = [_make_sk()]
        result = filter_sessions_by_target(sessions, "unknown:syntax")
        assert result == []


# ═══════════════════════════════════════════════════════════════════
# SchedulerManager
# ═══════════════════════════════════════════════════════════════════


class TestSchedulerManager:
    """SchedulerManager: schedule registration, fan-out."""

    def test_add_and_get_schedule(self):
        from src.l5_scheduler.manager import SchedulerManager, ScheduleDef

        mgr = SchedulerManager()
        sched = ScheduleDef(id="morning", cron="0 8 * * *", intent="早安", target="*")
        mgr.add_schedule(sched)
        assert mgr.get_schedule("morning") is not None
        assert mgr.get_schedule("morning").intent == "早安"

    def test_remove_schedule(self):
        from src.l5_scheduler.manager import SchedulerManager, ScheduleDef

        mgr = SchedulerManager()
        mgr.add_schedule(ScheduleDef(id="test", cron="* * * * *", intent="test"))
        mgr.remove_schedule("test")
        assert mgr.get_schedule("test") is None

    def test_list_schedules(self):
        from src.l5_scheduler.manager import SchedulerManager, ScheduleDef

        mgr = SchedulerManager()
        mgr.add_schedule(ScheduleDef(id="a", cron="", intent="a"))
        mgr.add_schedule(ScheduleDef(id="b", cron="", intent="b"))
        assert len(mgr.list_schedules()) == 2

    async def test_fan_out_all(self):
        from src.l5_scheduler.manager import SchedulerManager, ScheduleDef

        mgr = SchedulerManager(max_fan_out=100)
        mgr.add_schedule(ScheduleDef(id="test", cron="* * *", intent="test task", target="*"))

        sessions = [_make_sk(room_id="1"), _make_sk(room_id="2"), _make_sk(room_id="3")]
        triggers = await mgr.fan_out("test", sessions)
        assert len(triggers) == 3
        assert triggers[0].task_intent == "test task"

    async def test_fan_out_with_target_filter(self):
        from src.l5_scheduler.manager import SchedulerManager, ScheduleDef

        mgr = SchedulerManager()
        mgr.add_schedule(
            ScheduleDef(id="alice_only", cron="* * *", intent="alice task", target="user:alice")
        )

        sessions = [
            _make_sk(user_id="alice", room_id="1"),
            _make_sk(user_id="bob", room_id="2"),
        ]
        triggers = await mgr.fan_out("alice_only", sessions)
        assert len(triggers) == 1

    async def test_fan_out_respects_max_limit(self):
        from src.l5_scheduler.manager import SchedulerManager, ScheduleDef

        mgr = SchedulerManager(max_fan_out=2)
        mgr.add_schedule(ScheduleDef(id="big", cron="*", intent="big", target="*"))

        sessions = [_make_sk(room_id=str(i)) for i in range(10)]
        triggers = await mgr.fan_out("big", sessions)
        assert len(triggers) == 2  # capped

    async def test_fan_out_unknown_schedule(self):
        from src.l5_scheduler.manager import SchedulerManager

        mgr = SchedulerManager()
        triggers = await mgr.fan_out("nonexistent", [_make_sk()])
        assert triggers == []

    async def test_disabled_scheduler_returns_empty(self):
        from src.l5_scheduler.manager import SchedulerManager, ScheduleDef

        mgr = SchedulerManager(enabled=False)
        mgr.add_schedule(ScheduleDef(id="t", cron="*", intent="t"))
        triggers = await mgr.fan_out("t", [_make_sk()])
        assert triggers == []

    async def test_empty_sessions_returns_empty(self):
        from src.l5_scheduler.manager import SchedulerManager, ScheduleDef

        mgr = SchedulerManager()
        mgr.add_schedule(ScheduleDef(id="t", cron="*", intent="t"))
        triggers = await mgr.fan_out("t", [])
        assert triggers == []


# ═══════════════════════════════════════════════════════════════════
# Fan-out with PAUSED exclusion (include_paused=False)
# ═══════════════════════════════════════════════════════════════════


class TestPausedExclusion:
    """Fan-out uses L0.list_active_sessions(include_paused=False) — caller-side filter."""

    async def test_exclude_paused_sessions(self):
        """Sessions marked PAUSED should be excluded by caller (L0)."""
        from src.l5_scheduler.manager import SchedulerManager, ScheduleDef

        mgr = SchedulerManager()
        mgr.add_schedule(ScheduleDef(id="t", cron="*", intent="task", target="*"))

        # Only ACTIVE sessions are passed in (L0 already filtered)
        active_sessions = [_make_sk(room_id="active")]
        triggers = await mgr.fan_out("t", active_sessions)
        assert len(triggers) == 1
        assert triggers[0].session_key.room_id == "active"

    async def test_no_sessions_no_triggers(self):
        from src.l5_scheduler.manager import SchedulerManager, ScheduleDef

        mgr = SchedulerManager()
        mgr.add_schedule(ScheduleDef(id="t", cron="*", intent="task"))
        triggers = await mgr.fan_out("t", [])
        assert triggers == []

    async def test_triggers_have_correct_session_keys(self):
        from src.l5_scheduler.manager import SchedulerManager, ScheduleDef

        mgr = SchedulerManager()
        mgr.add_schedule(ScheduleDef(id="t", cron="*", intent="check", target="*"))

        sk1 = _make_sk(room_id="AAA")
        sk2 = _make_sk(room_id="BBB", user_id=None, type_="group")

        triggers = await mgr.fan_out("t", [sk1, sk2])
        assert triggers[0].session_key == sk1
        assert triggers[1].session_key == sk2
