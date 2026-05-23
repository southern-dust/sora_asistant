"""Tests for L2 Agent Orchestration — RuleBasedIA, MainAgent, session state machine.

Based on: docs/design/概要设计/L2-Agent编排中枢.md
"""

from __future__ import annotations

import pytest

from src.common.session_key import SessionKey
from src.common.models import StandardMessage
from src.l2_orchestrator.types import (
    RelationType,
    IAContext,
    IAHints,
    UserMessage,
    TaskSummary,
    PausedTaskSummary,
    SessionState,
    ConfirmSource,
    Task,
    PausedTask,
    RegretLevel,
)
from src.common.enums import TaskStatus as TaskStatusEnum
from src.l2_orchestrator.main_agent import MainAgent, RuleBasedIA


def _make_sk(room_id: str = "123") -> SessionKey:
    return SessionKey(
        adapter_name="telegram",
        room_id=room_id,
        sub_room=None,
        user_id=room_id,
        role_id="work_assistant",
        type="direct",
    )


def _make_msg(text: str, msg_id: str = "msg_1") -> StandardMessage:
    return StandardMessage(
        adapter_name="telegram",
        message_id=msg_id,
        timestamp=1000.0,
        trace_id=f"trace_{msg_id}",
        user_id="user_1",
        text=text,
    )


def _make_user_msg(text: str, msg_id: str = "msg_1") -> UserMessage:
    return UserMessage(
        message_id=msg_id,
        text=text,
        user_id="user_1",
        timestamp=1000.0,
    )


# ═══════════════════════════════════════════════════════════════════
# RuleBasedIA
# ═══════════════════════════════════════════════════════════════════


class TestRuleBasedIA:
    """RuleBasedIA: keyword-matching intent analysis."""

    def test_cancel_keyword(self):
        ia = RuleBasedIA()
        hints = ia.generate_hints([_make_user_msg("算了，不做了")])
        assert hints.potential_cancel is True
        assert len(hints.cancel_keywords_matched) > 0

    def test_confirm_pattern(self):
        ia = RuleBasedIA()
        hints = ia.generate_hints([_make_user_msg("确认")])
        assert hints.potential_confirm is True

    def test_confirm_english(self):
        ia = RuleBasedIA()
        hints = ia.generate_hints([_make_user_msg("yes")])
        assert hints.potential_confirm is True

    def test_pause_keyword(self):
        """PAUSE keywords trigger PAUSE relation."""
        ia = RuleBasedIA()
        ctx = IAContext(
            session_key=_make_sk(),
            pending_messages=[_make_user_msg("等一下")],
            active_tasks=[TaskSummary(task_id="t1", intent="查航班")],
            hints=ia.generate_hints([_make_user_msg("等一下")]),
        )
        output = ia.analyze(ctx)
        assert len(output.relationships) > 0
        assert output.relationships[0].type == RelationType.PAUSE

    def test_resume_with_paused_task(self):
        ia = RuleBasedIA()
        ctx = IAContext(
            session_key=_make_sk(),
            pending_messages=[_make_user_msg("继续")],
            paused_tasks=[
                PausedTaskSummary(task_id="t1", intent="查航班", paused_reason="user_pause")
            ],
            hints=ia.generate_hints([_make_user_msg("继续")]),
        )
        output = ia.analyze(ctx)
        assert len(output.relationships) > 0
        assert output.relationships[0].type == RelationType.RESUME

    def test_confirm_with_pending_confirm(self):
        from src.l2_orchestrator.types import PendingConfirm, ConfirmType, ConfirmSource, ConfirmStatus

        ia = RuleBasedIA()
        ctx = IAContext(
            session_key=_make_sk(),
            pending_messages=[_make_user_msg("确认")],
            pending_confirms=[
                PendingConfirm(
                    seq=1,
                    task_id="t1",
                    type=ConfirmType.CONFIRM,
                    source=ConfirmSource.CANCEL_RULE,
                    question_text="确定取消吗？",
                ),
            ],
            hints=IAHints(potential_confirm=True),
        )
        output = ia.analyze(ctx)
        assert len(output.relationships) > 0
        assert output.relationships[0].type == RelationType.CONFIRM

    def test_independent_default(self):
        ia = RuleBasedIA()
        ctx = IAContext(
            session_key=_make_sk(),
            pending_messages=[_make_user_msg("今天天气怎么样")],
            hints=IAHints(),
        )
        output = ia.analyze(ctx)
        assert len(output.relationships) > 0
        assert output.relationships[0].type == RelationType.INDEPENDENT

    def test_every_message_has_reply(self):
        """Every message gets a reply (per design principle)."""
        ia = RuleBasedIA()
        ctx = IAContext(
            session_key=_make_sk(),
            pending_messages=[_make_user_msg("hello"), _make_user_msg("world", "msg_2")],
            hints=IAHints(),
        )
        output = ia.analyze(ctx)
        assert "msg_1" in output.reply
        assert "msg_2" in output.reply

    def test_cancel_with_active_tasks(self):
        ia = RuleBasedIA()
        hints = ia.generate_hints([_make_user_msg("算了")])
        ctx = IAContext(
            session_key=_make_sk(),
            pending_messages=[_make_user_msg("算了")],
            active_tasks=[TaskSummary(task_id="t1", intent="查航班")],
            hints=hints,
        )
        output = ia.analyze(ctx)
        assert output.relationships[0].type == RelationType.CANCEL


# ═══════════════════════════════════════════════════════════════════
# MainAgent
# ═══════════════════════════════════════════════════════════════════


class TestMainAgent:
    """MainAgent: session state machine, message processing, task lifecycle."""

    @pytest.fixture
    def agent(self):
        return MainAgent(_make_sk())

    async def test_initial_state_idle(self, agent):
        assert agent.session_state == SessionState.IDLE
        assert len(agent.active_tasks) == 0
        assert len(agent.paused_tasks) == 0

    async def test_process_independent_creates_task(self, agent):
        msg = _make_msg("今天天气怎么样")
        output = await agent.process_message(msg)

        assert output.relationships[0].type == RelationType.INDEPENDENT
        assert len(agent.active_tasks) == 1
        # Should transition to WAITING_SUBTASK
        assert agent.session_state == SessionState.WAITING_SUBTASK

    async def test_process_cancel_removes_task(self, agent):
        # First create a task
        await agent.process_message(_make_msg("查航班"))
        assert len(agent.active_tasks) == 1

        # Then cancel it
        output = await agent.process_message(_make_msg("算了"))
        assert output.relationships[0].type == RelationType.CANCEL

    async def test_process_pause_moves_to_paused(self, agent):
        await agent.process_message(_make_msg("查航班"))
        task_id = list(agent.active_tasks.keys())[0]

        await agent.process_message(_make_msg("等一下"))
        assert task_id not in agent.active_tasks
        assert task_id in agent.paused_tasks
        assert agent.session_state == SessionState.IDLE

    async def test_process_resume_restores_task(self, agent):
        # Create and pause a task
        await agent.process_message(_make_msg("查航班"))
        task_id = list(agent.active_tasks.keys())[0]
        await agent.process_message(_make_msg("等一下"))
        assert task_id in agent.paused_tasks

        # Resume
        await agent.process_message(_make_msg("继续"))
        assert task_id in agent.active_tasks
        assert task_id not in agent.paused_tasks

    async def test_confirm_with_pending_confirm_window(self, agent):
        # Add a pending confirm manually
        from src.l2_orchestrator.types import PendingConfirm, ConfirmType, ConfirmSource, ConfirmStatus

        agent._add_pending_confirm(
            task_id="t1",
            source=ConfirmSource.CANCEL_RULE,
            question="确定取消吗？",
        )
        assert len(agent.pending_confirms) == 1
        assert agent.session_state == SessionState.WAITING_CONFIRM  # set by _add_pending_confirm? No...

    async def test_add_pending_confirm(self, agent):
        from src.l2_orchestrator.types import ConfirmSource

        agent._add_pending_confirm(
            task_id="t1",
            source=ConfirmSource.L3,
            question="确定执行吗？",
        )
        assert len(agent.pending_confirms) == 1
        assert agent.pending_confirms[0].seq == 1

    async def test_reply_on_confirm(self, agent):
        """_add_pending_confirm creates a confirm entry."""
        agent._add_pending_confirm("t1", ConfirmSource.CANCEL_RULE, "确定？")
        assert agent.pending_confirms[0].source == ConfirmSource.CANCEL_RULE

    async def test_multiple_independent_tasks(self, agent):
        await agent.process_message(_make_msg("task1"))
        await agent.process_message(_make_msg("task2", "msg_2"))
        assert len(agent.active_tasks) == 2

    async def test_complete_task_idle(self, agent):
        await agent.process_message(_make_msg("查航班"))
        task_id = list(agent.active_tasks.keys())[0]
        agent.complete_task(task_id)
        assert len(agent.active_tasks) == 0
        assert agent.session_state == SessionState.IDLE

    async def test_fail_task(self, agent):
        from src.common.enums import TaskStatus

        await agent.process_message(_make_msg("查航班"))
        task_id = list(agent.active_tasks.keys())[0]
        agent.fail_task(task_id)
        assert agent.active_tasks[task_id].status == TaskStatus.FAILED

    async def test_can_spawn_plan(self, agent):
        assert agent.can_spawn_plan()

        # Fill up to limit
        for i in range(3):
            agent.active_tasks[f"t{i}"] = Task(
                task_id=f"t{i}", intent=f"task {i}", status=TaskStatusEnum.RUNNING,
            )
        assert not agent.can_spawn_plan()

    async def test_system_last_said_updated(self, agent):
        msg = _make_msg("hello")
        output = await agent.process_message(msg)
        assert agent.system_last_said != ""

    async def test_recent_turns_accumulated(self, agent):
        msg = _make_msg("hello")
        await agent.process_message(msg)
        assert len(agent.recent_turns) >= 2  # user + assistant

    async def test_session_key_preserved(self, agent):
        assert agent.session_key.adapter_name == "telegram"
        assert agent.session_key.role_id == "work_assistant"


# ═══════════════════════════════════════════════════════════════════
# Session state machine
# ═══════════════════════════════════════════════════════════════════


class TestSessionStateMachine:
    """Session state transitions."""

    async def test_idle_to_waiting_subtask(self):
        agent = MainAgent(_make_sk())
        assert agent.session_state == SessionState.IDLE
        await agent.process_message(_make_msg("do something"))
        assert agent.session_state == SessionState.WAITING_SUBTASK

    async def test_waiting_subtask_to_idle_on_complete(self):
        agent = MainAgent(_make_sk())
        await agent.process_message(_make_msg("do something"))
        task_id = list(agent.active_tasks.keys())[0]
        agent.complete_task(task_id)
        assert agent.session_state == SessionState.IDLE

    async def test_pause_back_to_idle(self):
        agent = MainAgent(_make_sk())
        await agent.process_message(_make_msg("do something"))
        await agent.process_message(_make_msg("等一下"))
        assert agent.session_state == SessionState.IDLE

    async def test_cancel_back_to_idle(self):
        agent = MainAgent(_make_sk())
        await agent.process_message(_make_msg("do something"))
        await agent.process_message(_make_msg("算了"))
        assert agent.session_state == SessionState.IDLE


# ═══════════════════════════════════════════════════════════════════
# Regret level
# ═══════════════════════════════════════════════════════════════════


class TestRegretLevel:
    """CANCEL with regret_level triggers confirmation instead of immediate cancel."""

    async def test_high_regret_creates_pending_confirm(self):
        agent = MainAgent(_make_sk())
        # Create a task with HIGH regret
        agent._task_counter += 1
        task_id = f"plan:{agent.session_key.to_key()}:t{agent._task_counter}"
        task = Task(
            task_id=task_id,
            intent="付款操作",
            regret_level=RegretLevel.HIGH.value,
        )
        agent.active_tasks[task_id] = task

        # Process cancel message
        await agent.process_message(_make_msg("算了"))
        # Should have created a pending confirm instead of directly cancelling
        assert len(agent.pending_confirms) >= 1
        assert agent.session_state == SessionState.WAITING_CONFIRM

    async def test_low_regret_cancels_directly(self):
        agent = MainAgent(_make_sk())
        # Create a task with LOW regret
        agent._task_counter += 1
        task_id = f"plan:{agent.session_key.to_key()}:t{agent._task_counter}"
        task = Task(
            task_id=task_id,
            intent="搜索信息",
            regret_level=RegretLevel.NONE.value,
        )
        agent.active_tasks[task_id] = task

        # Process cancel message
        await agent.process_message(_make_msg("算了"))
        # LOW regret → direct cancel, no pending confirm
        assert len(agent.pending_confirms) == 0
        assert task_id not in agent.active_tasks

    async def test_quick_cancel_skips_confirm(self):
        agent = MainAgent(_make_sk())
        agent.user_quick_cancel_mode = True

        # Create a task with HIGH regret
        agent._task_counter += 1
        task_id = f"plan:{agent.session_key.to_key()}:t{agent._task_counter}"
        task = Task(
            task_id=task_id,
            intent="付款操作",
            regret_level=RegretLevel.HIGH.value,
        )
        agent.active_tasks[task_id] = task

        # Cancel should skip confirmation due to quick_cancel_mode
        await agent.process_message(_make_msg("算了"))
        assert len(agent.pending_confirms) == 0
        assert task_id not in agent.active_tasks
