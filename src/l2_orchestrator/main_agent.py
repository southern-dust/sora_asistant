"""L2 MainAgent — session state machine, rule-based IA, message routing.

Design: docs/design/概要设计/L2-Agent编排中枢.md
v1: Rule-based IA (no LLM). Full LLM IA deferred to integration phase.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections import deque
from typing import Any

from .types import (
    RelationType,
    RelationOutput,
    IAOutput,
    IAContext,
    IAHints,
    UserMessage,
    TaskSummary,
    PausedTaskSummary,
    Turn,
    PendingConfirm,
    PausedTask,
    Task,
    SessionState,
    ConfirmType,
    ConfirmSource,
    ConfirmStatus,
    RegretLevel,
)
from src.common.session_key import SessionKey
from src.common.enums import TaskStatus
from src.common.models import StandardMessage

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════
# Rule-based IA (v1 — no LLM)
# ═══════════════════════════════════════════════════════════════════

CANCEL_KEYWORDS = ["算了", "不去了", "取消", "不用了", "stop", "cancel"]
CONFIRM_PATTERNS = ["确认", "是的", "好的", "继续", "yes", "ok", "confirm"]
PAUSE_KEYWORDS = ["等一下", "先暂停", "待会", "pause", "wait"]
RESUME_KEYWORDS = ["继续", "resume", "恢复"]


class RuleBasedIA:
    """Rule-based IntentAnalyzer (v1 — no LLM).

    Generates hints from CancelMatcher/ConfirmMatcher and classifies
    messages using keyword matching + simple heuristics.
    """

    def generate_hints(self, messages: list[UserMessage]) -> IAHints:
        """Run lightweight rule engines on messages."""
        hints = IAHints()
        for msg in messages:
            text = (msg.text or "").lower()
            # Cancel keywords
            for kw in CANCEL_KEYWORDS:
                if kw.lower() in text:
                    hints.potential_cancel = True
                    hints.cancel_keywords_matched.append(kw)
                    break
            # Confirm patterns
            for pattern in CONFIRM_PATTERNS:
                if pattern.lower() in text:
                    hints.potential_confirm = True
                    break
        return hints

    def analyze(self, context: IAContext) -> IAOutput:
        """Analyze intent using rule-based heuristics.

        Priority: RESUME > CONFIRM > PAUSE > CANCEL > INDEPENDENT
        """
        messages = context.pending_messages
        replies: dict[str, str] = {}
        relationships: list[RelationOutput] = []
        hints = context.hints

        for msg in messages:
            text = (msg.text or "").lower()
            msg_id = msg.message_id

            # ── RESUME: user wants to continue paused task ──
            if (
                context.paused_tasks
                and any(kw in text for kw in RESUME_KEYWORDS)
            ):
                paused = context.paused_tasks[0]
                replies[msg_id] = f"好的，继续之前的任务：{paused.intent}"
                relationships.append(
                    RelationOutput(
                        type=RelationType.RESUME,
                        target_task_ids=[paused.task_id],
                        message_summary=msg.text or "",
                    )
                )
                continue

            # ── CONFIRM: user answering a pending confirm ──
            if context.pending_confirms and hints.potential_confirm:
                pc = context.pending_confirms[0]
                action = "accept"
                if any(kw in text for kw in ["不", "取消", "no", "reject"]):
                    action = "reject"
                replies[msg_id] = "确认收到。"
                relationships.append(
                    RelationOutput(
                        type=RelationType.CONFIRM,
                        confirm={"seq": pc.seq, "action": action},
                        message_summary=msg.text or "",
                    )
                )
                continue

            # ── PAUSE: user wants to pause ──
            if any(kw in text for kw in PAUSE_KEYWORDS):
                if context.active_tasks:
                    task = context.active_tasks[0]
                    replies[msg_id] = f"已暂停任务：{task.intent}。随时说'继续'来恢复。"
                    relationships.append(
                        RelationOutput(
                            type=RelationType.PAUSE,
                            target_task_ids=[task.task_id],
                            message_summary=msg.text or "",
                        )
                    )
                    continue

            # ── CANCEL: user wants to cancel ──
            if hints.potential_cancel and context.active_tasks:
                task = context.active_tasks[0]
                replies[msg_id] = f"已取消任务：{task.intent}"
                relationships.append(
                    RelationOutput(
                        type=RelationType.CANCEL,
                        target_task_ids=[task.task_id],
                        message_summary=msg.text or "",
                    )
                )
                continue

            # ── Default: INDEPENDENT ──
            replies[msg_id] = f"收到：{msg.text or '(无内容)'}"
            relationships.append(
                RelationOutput(
                    type=RelationType.INDEPENDENT,
                    message_summary=msg.text or "",
                )
            )

        return IAOutput(reply=replies, relationships=relationships)


# ═══════════════════════════════════════════════════════════════════
# MainAgent
# ═══════════════════════════════════════════════════════════════════


class MainAgent:
    """Per-session agent — session state machine, message routing, task management.

    Two concurrent coroutines:
      - _consume_inbound(): user messages → IA → reply → handle relations
      - _consume_notifications(): sub-agent results → compose responses

    v1: Rule-based IA only. Full LLM IA deferred.
    """

    def __init__(
        self,
        session_key: SessionKey,
        ia: RuleBasedIA | None = None,
    ) -> None:
        self.session_key = session_key
        self.agent_id = f"main:{session_key.to_key()}"

        # Session state machine
        self.session_state: SessionState = SessionState.IDLE

        # Task management
        self.active_tasks: dict[str, Task] = {}
        self.paused_tasks: dict[str, PausedTask] = {}
        self._task_counter = 0

        # Confirmation window
        self.pending_confirms: deque[PendingConfirm] = deque()
        self._confirm_seq = 0

        # Message queues
        self.inbound_queue: asyncio.Queue[StandardMessage] = asyncio.Queue()
        self.notify_queue: asyncio.Queue[Any] = asyncio.Queue()

        # Conversation history
        self.recent_turns: list[Turn] = []
        self.system_last_said: str = ""
        self.previous_messages: list[UserMessage] = []

        # IA
        self._ia = ia or RuleBasedIA()

        # Rules
        self.user_quick_cancel_mode: bool = False

        # Pending spawn queue (for concurrency limiting)
        self._pending_spawn_queue: deque[dict] = deque()

        # Running flag
        self._running: bool = False

    # ═══════════════════════════════════════════════════════════════
    # Message handling
    # ═══════════════════════════════════════════════════════════════

    async def enqueue_message(self, msg: StandardMessage) -> None:
        """L1 → L2: push a message into the inbound queue."""
        await self.inbound_queue.put(msg)

    async def process_message(self, msg: StandardMessage) -> IAOutput:
        """Process a single user message through the IA pipeline.

        This is the simplified single-message entry point for testing.
        Full _drain_inbound() with batching is in _consume_inbound().
        """
        user_msg = UserMessage(
            message_id=msg.message_id,
            text=msg.text,
            user_id=msg.user_id,
            timestamp=msg.timestamp,
            source=msg.source,
        )

        # Build IA context
        hints = self._ia.generate_hints([user_msg])
        context = IAContext(
            session_key=self.session_key,
            pending_messages=[user_msg],
            active_tasks=[
                TaskSummary(
                    task_id=t.task_id,
                    intent=t.intent,
                    task_type=t.task_type,
                    status=t.status.value,
                )
                for t in self.active_tasks.values()
            ],
            paused_tasks=[
                PausedTaskSummary(
                    task_id=pt.task_id,
                    intent=pt.intent,
                    paused_reason=pt.paused_reason,
                )
                for pt in self.paused_tasks.values()
            ],
            previous_messages=self.previous_messages,
            system_last_said=self.system_last_said,
            recent_turns=self.recent_turns,
            hints=hints,
            pending_confirms=list(self.pending_confirms),
        )

        # Run IA
        output = self._ia.analyze(context)

        # Update state
        self.system_last_said = list(output.reply.values())[0] if output.reply else ""
        self.previous_messages = [user_msg]
        self.recent_turns.append(Turn(role="user", content=msg.text or "", timestamp=msg.timestamp))
        self.recent_turns.append(Turn(role="assistant", content=self.system_last_said, timestamp=time.time()))
        if len(self.recent_turns) > 20:
            self.recent_turns = self.recent_turns[-20:]

        # Handle relations
        for rel in output.relationships:
            self._handle_relation(rel)

        return output

    def _handle_relation(self, rel: RelationOutput) -> None:
        """Route relation to appropriate handler."""
        handler = {
            RelationType.RESUME: self._handle_resume,
            RelationType.CONFIRM: self._handle_confirm,
            RelationType.PAUSE: self._handle_pause,
            RelationType.CANCEL: self._handle_cancel,
            RelationType.OVERRIDE: self._handle_override,
            RelationType.INDEPENDENT: self._handle_independent,
            RelationType.ADD_ON: self._handle_independent,  # same as INDEPENDENT for v1
            RelationType.MERGE: self._handle_merge,
            RelationType.SEQUENTIAL: self._handle_sequential,
        }.get(rel.type)
        if handler:
            handler(rel)

    # ═══════════════════════════════════════════════════════════════
    # Relation handlers
    # ═══════════════════════════════════════════════════════════════

    def _handle_resume(self, rel: RelationOutput) -> None:
        """RESUME: restore paused task to active."""
        for task_id in rel.target_task_ids:
            if task_id in self.paused_tasks:
                pt = self.paused_tasks.pop(task_id)
                task = Task(
                    task_id=task_id,
                    intent=pt.intent,
                    status=TaskStatus.RUNNING,
                    started_at=time.time(),
                )
                self.active_tasks[task_id] = task
                self._set_session_state(SessionState.WAITING_SUBTASK)
                logger.info("Task resumed: %s", task_id)

    def _handle_confirm(self, rel: RelationOutput) -> None:
        """CONFIRM: process user confirmation against pending_confirms."""
        if rel.confirm is None:
            return
        # Remove matching pending confirms
        seq = rel.confirm.get("seq")
        action = rel.confirm.get("action", "accept")
        to_remove = [pc for pc in self.pending_confirms if pc.seq == seq]
        for pc in to_remove:
            self.pending_confirms.remove(pc)
            pc.status = ConfirmStatus.ANSWERED
            logger.info("Confirm #%d: %s", seq, action)

        if not self.pending_confirms:
            if self.active_tasks:
                self._set_session_state(SessionState.WAITING_SUBTASK)
            else:
                self._set_session_state(SessionState.IDLE)

    def _handle_pause(self, rel: RelationOutput) -> None:
        """PAUSE: move task from active to paused."""
        for task_id in rel.target_task_ids:
            if task_id in self.active_tasks:
                task = self.active_tasks.pop(task_id)
                pt = PausedTask(
                    task_id=task_id,
                    agent_type="plan",
                    intent=task.intent,
                    paused_at=None,
                    paused_reason="user_pause",
                )
                self.paused_tasks[task_id] = pt
                # Auto-reject L3 type pending_confirms for this task
                to_remove = [
                    pc for pc in self.pending_confirms
                    if pc.task_id == task_id and pc.source == ConfirmSource.L3
                ]
                for pc in to_remove:
                    self.pending_confirms.remove(pc)
                logger.info("Task paused: %s", task_id)

        if not self.active_tasks:
            self._set_session_state(SessionState.IDLE)

    def _handle_cancel(self, rel: RelationOutput) -> None:
        """CANCEL: terminate task (with regret check)."""
        for task_id in rel.target_task_ids:
            if task_id in self.active_tasks:
                task = self.active_tasks.pop(task_id)
                # regret_level check
                if task.regret_level in (RegretLevel.MEDIUM.value, RegretLevel.HIGH.value):
                    if not self.user_quick_cancel_mode:
                        # Create pending confirm for cancel
                        self._add_pending_confirm(
                            task_id=task_id,
                            source=ConfirmSource.CANCEL_RULE,
                            question=f"确定要取消任务 '{task.intent}' 吗？",
                        )
                        self._set_session_state(SessionState.WAITING_CONFIRM)
                        return
                logger.info("Task cancelled: %s", task_id)

        if not self.active_tasks:
            self._set_session_state(SessionState.IDLE)

    def _handle_independent(self, rel: RelationOutput) -> None:
        """INDEPENDENT/ADD_ON: spawn new PlanAgent."""
        self._task_counter += 1
        task_id = f"plan:{self.session_key.to_key()}:t{self._task_counter}"
        task = Task(
            task_id=task_id,
            intent=rel.message_summary,
            status=TaskStatus.RUNNING,
            started_at=time.time(),
        )
        self.active_tasks[task_id] = task
        self._set_session_state(SessionState.WAITING_SUBTASK)
        logger.info("Task spawned: %s", task_id)

    def _handle_override(self, rel: RelationOutput) -> None:
        """OVERRIDE: replace existing task."""
        for task_id in rel.target_task_ids:
            if task_id in self.active_tasks:
                old = self.active_tasks.pop(task_id)
                logger.info("Task overridden: %s → new", task_id)
        self._handle_independent(rel)

    def _handle_merge(self, rel: RelationOutput) -> None:
        """MERGE: refine same intent — v1 logs only."""
        logger.info("Merge: %s", rel.message_summary)

    def _handle_sequential(self, rel: RelationOutput) -> None:
        """SEQUENTIAL: queue task after upstream completes."""
        self._pending_spawn_queue.append({"relation": rel})
        logger.info("Task queued: %s", rel.message_summary)

    # ═══════════════════════════════════════════════════════════════
    # Confirmation management
    # ═══════════════════════════════════════════════════════════════

    def _add_pending_confirm(
        self,
        task_id: str,
        source: ConfirmSource,
        question: str,
        confirm_type: ConfirmType = ConfirmType.CONFIRM,
    ) -> None:
        self._confirm_seq += 1
        pc = PendingConfirm(
            seq=self._confirm_seq,
            task_id=task_id,
            type=confirm_type,
            source=source,
            question_text=question,
        )
        self.pending_confirms.append(pc)
        # Trim window
        while len(self.pending_confirms) > 3:
            self.pending_confirms.popleft()
        # Activate WAITING_CONFIRM when window is non-empty
        self._set_session_state(SessionState.WAITING_CONFIRM)

    # ═══════════════════════════════════════════════════════════════
    # Session state machine
    # ═══════════════════════════════════════════════════════════════

    def _set_session_state(self, state: SessionState) -> None:
        old = self.session_state
        self.session_state = state
        logger.debug("Session state: %s → %s", old.value, state.value)

    # ═══════════════════════════════════════════════════════════════
    # Task lifecycle helpers
    # ═══════════════════════════════════════════════════════════════

    def complete_task(self, task_id: str) -> None:
        if task_id in self.active_tasks:
            del self.active_tasks[task_id]
            if not self.active_tasks:
                self._set_session_state(SessionState.IDLE)

    def fail_task(self, task_id: str) -> None:
        if task_id in self.active_tasks:
            self.active_tasks[task_id].status = TaskStatus.FAILED
            logger.warning("Task failed: %s", task_id)

    def can_spawn_plan(self, max_concurrent: int = 3) -> bool:
        return len(self.active_tasks) < max_concurrent
