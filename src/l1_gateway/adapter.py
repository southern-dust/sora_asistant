"""L1 Multi-Channel Gateway — BaseAdapter, message normalization, SessionKey construction.

Design: docs/design/概要设计/L1-多渠道接入网关.md
v1: BaseAdapter + stubbed platform adapters. No real Telegram/Discord SDK integration.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from src.common.session_key import SessionKey
from src.common.models import StandardMessage, Target, MessageContent, SendResult


class BaseAdapter(ABC):
    """Abstract platform adapter — normalizes platform events to StandardMessage.

    v1: Telegram and Discord adapters inherit from this.
    L1 responsibility: receive → normalize → enqueue. Zero business logic.
    """

    role_id: str  # From L6 config, injected at construction

    @abstractmethod
    def _normalize(self, platform_event: object) -> list[StandardMessage]:
        """Convert platform-specific event to one or more StandardMessages."""
        ...

    async def send_message(
        self, target: Target, content: MessageContent
    ) -> SendResult:
        """Send a reply to the platform. v1: stub that always succeeds."""
        return SendResult(success=True, message_id=f"sent_{target.adapter_name}")

    def build_session_key(
        self,
        msg: StandardMessage,
        type_: str,
    ) -> SessionKey:
        """Construct SessionKey from StandardMessage + adapter role_id.

        Args:
            msg: Normalized message from _normalize().
            type_: Session type — "direct", "group", "topic", "channel".

        Returns:
            A 6-field SessionKey ready for message queue routing.
        """
        return SessionKey(
            adapter_name=msg.adapter_name,
            room_id=msg.room_id or msg.user_id,
            sub_room=msg.sub_room,
            user_id=msg.user_id if type_ == "direct" else None,
            role_id=self.role_id,
            type=type_,  # type: ignore[arg-type]
        )


# ═══════════════════════════════════════════════════════════════════
# Telegram adapter (v1 stub)
# ═══════════════════════════════════════════════════════════════════


class TelegramAdapter(BaseAdapter):
    """Telegram bot adapter. v1: stub — no python-telegram-bot SDK integration."""

    def __init__(self, role_id: str, token: str = "") -> None:
        self.role_id = role_id
        self.token = token

    def _normalize(self, platform_event: object) -> list[StandardMessage]:
        """Stub: returns empty list. Real implementation wraps python-telegram-bot."""
        return []

    @staticmethod
    def normalize_direct_message(
        user_id: str,
        text: str,
        message_id: str = "tg_1",
        trace_id: str = "trace_1",
    ) -> StandardMessage:
        """Helper: construct a StandardMessage for Telegram direct chat.

        Used for testing and simulated messages.
        """
        return StandardMessage(
            adapter_name="telegram",
            message_id=message_id,
            timestamp=0.0,
            trace_id=trace_id,
            user_id=user_id,
            room_id=user_id,
            text=text,
        )

    @staticmethod
    def normalize_group_message(
        user_id: str,
        chat_id: str,
        text: str,
        message_id: str = "tg_1",
        trace_id: str = "trace_1",
        topic_id: str | None = None,
    ) -> StandardMessage:
        """Helper: construct a StandardMessage for Telegram group chat."""
        return StandardMessage(
            adapter_name="telegram",
            message_id=message_id,
            timestamp=0.0,
            trace_id=trace_id,
            user_id=user_id,
            room_id=chat_id,
            sub_room=topic_id,
            text=text,
        )


# ═══════════════════════════════════════════════════════════════════
# Discord adapter (v1 stub)
# ═══════════════════════════════════════════════════════════════════


class DiscordAdapter(BaseAdapter):
    """Discord bot adapter. v1: stub — no discord.py SDK integration."""

    def __init__(self, role_id: str, token: str = "") -> None:
        self.role_id = role_id
        self.token = token

    def _normalize(self, platform_event: object) -> list[StandardMessage]:
        """Stub: returns empty list."""
        return []

    @staticmethod
    def normalize_dm(
        user_id: str,
        text: str,
        message_id: str = "dc_1",
        trace_id: str = "trace_1",
    ) -> StandardMessage:
        """Helper: construct a StandardMessage for Discord DM."""
        return StandardMessage(
            adapter_name="discord",
            message_id=message_id,
            timestamp=0.0,
            trace_id=trace_id,
            user_id=user_id,
            room_id=user_id,
            text=text,
        )

    @staticmethod
    def normalize_channel_message(
        user_id: str,
        guild_id: str,
        channel_id: str,
        text: str,
        message_id: str = "dc_1",
        trace_id: str = "trace_1",
    ) -> StandardMessage:
        """Helper: construct a StandardMessage for Discord channel."""
        return StandardMessage(
            adapter_name="discord",
            message_id=message_id,
            timestamp=0.0,
            trace_id=trace_id,
            user_id=user_id,
            room_id=guild_id,
            sub_room=channel_id,
            text=text,
        )
