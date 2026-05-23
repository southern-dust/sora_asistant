"""L5 Scheduled Task Scheduler — cron trigger → session fan-out → StandardMessage injection.

Design: docs/design/概要设计/L5-定时任务调度.md
v1: ScheduledTaskTrigger + target filtering + fan-out logic. APScheduler integration deferred.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Literal

from src.common.session_key import SessionKey
from src.common.models import StandardMessage


# ═══════════════════════════════════════════════════════════════════
# ScheduledTaskTrigger
# ═══════════════════════════════════════════════════════════════════


@dataclass
class ScheduledTaskTrigger:
    """L5 cron trigger → converted to virtual StandardMessage for L2 injection.

    Design: docs/design/概要设计/L5-定时任务调度.md §4
    """

    schedule_id: str  # Matches L6 scheduler.schedules[].id
    trigger_reason: str  # "cron" | "manual"
    trigger_time: float  # Unix timestamp
    task_intent: str  # schedule_def.intent — user intent description
    session_key: SessionKey  # Target session

    def to_standard_message(self) -> StandardMessage:
        """Convert trigger to StandardMessage for message queue injection.

        Mapping rules (per §4):
          - source = "scheduled" (IA distinguishes real vs scheduled)
          - text = self.task_intent
          - adapter_name / room_id / sub_room / user_id = from session_key
          - trace_id = UUID4 (independent trace)
          - message_id = f"sched_{schedule_id}_{trigger_time}"
        """
        return StandardMessage(
            adapter_name=self.session_key.adapter_name,
            message_id=f"sched_{self.schedule_id}_{self.trigger_time:.0f}",
            timestamp=self.trigger_time,
            trace_id=str(uuid.uuid4()),
            user_id=self.session_key.user_id or "scheduled",
            room_id=self.session_key.room_id,
            sub_room=self.session_key.sub_room,
            text=self.task_intent,
            source="scheduled",
        )


# ═══════════════════════════════════════════════════════════════════
# Target filtering
# ═══════════════════════════════════════════════════════════════════


def filter_sessions_by_target(
    sessions: list[SessionKey],
    target: str,
) -> list[SessionKey]:
    """Filter sessions by L5 schedule target expression.

    Target syntax:
      - "*"            → all sessions
      - "user:<id>"    → sessions where user_id matches (direct only)
      - "session:<key>" → exact match on session_key.to_key()
      - "session/<key>" → same as above (alternate syntax)
      - "role:<id>"    → sessions where role_id matches

    Args:
        sessions: Candidate sessions from L0.list_active_sessions().
        target: Target expression from schedule definition.

    Returns:
        Filtered list of matching sessions.
    """
    if target == "*":
        return list(sessions)

    if target.startswith("user:") and (user_id := target[len("user:"):]):
        return [sk for sk in sessions if sk.user_id == user_id]

    if target.startswith("session:"):
        key = target[len("session:"):]
        return [sk for sk in sessions if sk.to_key() == key]

    if target.startswith("session/"):
        key = target[len("session/"):]
        # Convert / to : for matching
        key = key.replace("/", ":")
        return [sk for sk in sessions if sk.to_key() == key]

    if target.startswith("role:"):
        role_id = target[len("role:"):]
        return [sk for sk in sessions if sk.role_id == role_id]

    # Unknown target syntax → return empty
    return []


# ═══════════════════════════════════════════════════════════════════
# SchedulerManager
# ═══════════════════════════════════════════════════════════════════


@dataclass
class ScheduleDef:
    """Schedule definition from L6 config."""

    id: str
    cron: str
    intent: str
    target: str = "*"  # "*" | "user:<id>" | "session:<key>" | "role:<id>"
    bypass_orchestration: bool = False  # True = Type A (direct to L4/L6)
    priority: str = "low"


class SchedulerManager:
    """L5 scheduler — manages schedule definitions and triggers fan-out.

    v1: In-memory schedule registry + fan-out logic.
    APScheduler (AsyncIOScheduler) integration deferred to integration phase.
    """

    def __init__(self, max_fan_out: int = 100, enabled: bool = True) -> None:
        self.enabled = enabled
        self.max_fan_out = max_fan_out
        self._schedules: dict[str, ScheduleDef] = {}

    def add_schedule(self, schedule: ScheduleDef) -> None:
        """Register a schedule definition."""
        self._schedules[schedule.id] = schedule

    def remove_schedule(self, schedule_id: str) -> None:
        """Remove a schedule definition."""
        self._schedules.pop(schedule_id, None)

    def get_schedule(self, schedule_id: str) -> ScheduleDef | None:
        """Get schedule definition by ID."""
        return self._schedules.get(schedule_id)

    def list_schedules(self) -> list[ScheduleDef]:
        """List all registered schedules."""
        return list(self._schedules.values())

    async def fan_out(
        self,
        schedule_id: str,
        active_sessions: list[SessionKey],
        trigger_reason: str = "cron",
    ) -> list[ScheduledTaskTrigger]:
        """Fan out a schedule to matching active sessions.

        Args:
            schedule_id: Schedule definition ID.
            active_sessions: Sessions from L0.list_active_sessions(include_paused=False).
            trigger_reason: "cron" | "manual".

        Returns:
            List of ScheduledTaskTrigger objects (one per matched session).
        """
        import time

        if not self.enabled:
            return []

        schedule = self._schedules.get(schedule_id)
        if schedule is None:
            return []

        # Filter by target
        matched = filter_sessions_by_target(active_sessions, schedule.target)

        # Respect max_fan_out limit
        matched = matched[: self.max_fan_out]

        # Construct triggers
        triggers = []
        trigger_time = time.time()
        for sk in matched:
            trigger = ScheduledTaskTrigger(
                schedule_id=schedule.id,
                trigger_reason=trigger_reason,
                trigger_time=trigger_time,
                task_intent=schedule.intent,
                session_key=sk,
            )
            triggers.append(trigger)

        return triggers
