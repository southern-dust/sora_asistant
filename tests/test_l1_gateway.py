"""Tests for L1 Multi-Channel Gateway — SessionKey construction, adapter stubs, normalization.

Based on: docs/design/概要设计/L1-多渠道接入网关.md
"""

from __future__ import annotations

import pytest

from src.common.session_key import SessionKey
from src.common.models import Target, MessageContent


# ═══════════════════════════════════════════════════════════════════
# SessionKey construction
# ═══════════════════════════════════════════════════════════════════


class TestSessionKeyConstruction:
    """build_session_key() — converts StandardMessage → SessionKey based on type."""

    def test_direct_chat(self):
        from src.l1_gateway.adapter import TelegramAdapter

        adapter = TelegramAdapter(role_id="work_assistant")
        msg = TelegramAdapter.normalize_direct_message("user_123", "Hello!")

        sk = adapter.build_session_key(msg, "direct")
        assert sk.adapter_name == "telegram"
        assert sk.user_id == "user_123"
        assert sk.role_id == "work_assistant"
        assert sk.type == "direct"

    def test_group_chat(self):
        from src.l1_gateway.adapter import TelegramAdapter

        adapter = TelegramAdapter(role_id="work_assistant")
        msg = TelegramAdapter.normalize_group_message("user_456", "-100123", "Hello group!")

        sk = adapter.build_session_key(msg, "group")
        assert sk.adapter_name == "telegram"
        assert sk.user_id is None  # group chat: user_id = None
        assert sk.room_id == "-100123"
        assert sk.type == "group"

    def test_topic_chat(self):
        from src.l1_gateway.adapter import TelegramAdapter

        adapter = TelegramAdapter(role_id="work_assistant")
        msg = TelegramAdapter.normalize_group_message(
            "user_456", "-100123", "topic msg", topic_id="thread_5"
        )

        sk = adapter.build_session_key(msg, "topic")
        assert sk.sub_room == "thread_5"
        assert sk.type == "topic"

    def test_discord_dm(self):
        from src.l1_gateway.adapter import DiscordAdapter

        adapter = DiscordAdapter(role_id="game_helper")
        msg = DiscordAdapter.normalize_dm("user_789", "play game?")

        sk = adapter.build_session_key(msg, "direct")
        assert sk.adapter_name == "discord"
        assert sk.user_id == "user_789"
        assert sk.type == "direct"

    def test_discord_channel(self):
        from src.l1_gateway.adapter import DiscordAdapter

        adapter = DiscordAdapter(role_id="game_helper")
        msg = DiscordAdapter.normalize_channel_message(
            "user_789", "guild_111", "channel_222", "hello channel"
        )

        sk = adapter.build_session_key(msg, "channel")
        assert sk.adapter_name == "discord"
        assert sk.user_id is None
        assert sk.room_id == "guild_111"
        assert sk.sub_room == "channel_222"
        assert sk.type == "channel"

    def test_different_roles_produce_different_keys(self):
        """Same user, different role_id → different SessionKey (memory isolation)."""
        from src.l1_gateway.adapter import TelegramAdapter

        work = TelegramAdapter(role_id="work_assistant")
        personal = TelegramAdapter(role_id="personal_assistant")
        msg = TelegramAdapter.normalize_direct_message("user_123", "Hello")

        sk_work = work.build_session_key(msg, "direct")
        sk_personal = personal.build_session_key(msg, "direct")

        assert sk_work != sk_personal
        assert sk_work.to_key() != sk_personal.to_key()


# ═══════════════════════════════════════════════════════════════════
# Adapter construction
# ═══════════════════════════════════════════════════════════════════


class TestAdapterConstruction:
    """Adapter instantiation — role_id binding, token storage."""

    def test_telegram_adapter_construction(self):
        from src.l1_gateway.adapter import TelegramAdapter

        adapter = TelegramAdapter(role_id="work_assistant", token="test_token")
        assert adapter.role_id == "work_assistant"
        assert adapter.token == "test_token"

    def test_discord_adapter_construction(self):
        from src.l1_gateway.adapter import DiscordAdapter

        adapter = DiscordAdapter(role_id="game_helper", token="dc_token")
        assert adapter.role_id == "game_helper"
        assert adapter.token == "dc_token"


# ═══════════════════════════════════════════════════════════════════
# Message normalization (stubs)
# ═══════════════════════════════════════════════════════════════════


class TestMessageNormalization:
    """StandardMessage construction via helper methods."""

    def test_telegram_direct_message_fields(self):
        from src.l1_gateway.adapter import TelegramAdapter

        msg = TelegramAdapter.normalize_direct_message("user_1", "hi", message_id="msg_42")
        assert msg.adapter_name == "telegram"
        assert msg.text == "hi"
        assert msg.user_id == "user_1"
        assert msg.message_id == "msg_42"
        assert msg.source == "user"

    def test_telegram_group_message_fields(self):
        from src.l1_gateway.adapter import TelegramAdapter

        msg = TelegramAdapter.normalize_group_message(
            "u1", "-100", "group text", topic_id="topic_1"
        )
        assert msg.adapter_name == "telegram"
        assert msg.room_id == "-100"
        assert msg.sub_room == "topic_1"
        assert msg.user_id == "u1"  # StandardMessage.user_id never None

    def test_discord_dm_fields(self):
        from src.l1_gateway.adapter import DiscordAdapter

        msg = DiscordAdapter.normalize_dm("u2", "dm text", trace_id="trace_xyz")
        assert msg.adapter_name == "discord"
        assert msg.trace_id == "trace_xyz"
        assert msg.room_id == "u2"  # DM: room_id = user_id

    def test_discord_channel_fields(self):
        from src.l1_gateway.adapter import DiscordAdapter

        msg = DiscordAdapter.normalize_channel_message("u3", "g1", "c2", "channel text")
        assert msg.adapter_name == "discord"
        assert msg.room_id == "g1"
        assert msg.sub_room == "c2"

    def test__normalize_stub_returns_empty(self):
        from src.l1_gateway.adapter import TelegramAdapter, DiscordAdapter

        tg = TelegramAdapter(role_id="work")
        dc = DiscordAdapter(role_id="work")
        assert tg._normalize({}) == []
        assert dc._normalize({}) == []


# ═══════════════════════════════════════════════════════════════════
# send_message
# ═══════════════════════════════════════════════════════════════════


class TestSendMessage:
    """send_message — always succeeds in v1 (stub)."""

    async def test_send_message_succeeds(self):
        from src.l1_gateway.adapter import TelegramAdapter

        adapter = TelegramAdapter(role_id="work")
        target = Target(adapter_name="telegram", room_id="123", sub_room=None, user_id="123")
        content = MessageContent(text="Hello!")
        result = await adapter.send_message(target, content)
        assert result.success
        assert result.message_id is not None

    async def test_send_message_discord(self):
        from src.l1_gateway.adapter import DiscordAdapter

        adapter = DiscordAdapter(role_id="work")
        target = Target(adapter_name="discord", room_id="456", sub_room="ch_1", user_id=None)
        content = MessageContent(text="Reply", parse_mode="markdown")
        result = await adapter.send_message(target, content)
        assert result.success


# ═══════════════════════════════════════════════════════════════════
# SessionKey semantic difference (StandardMessage.user_id vs SessionKey.user_id)
# ═══════════════════════════════════════════════════════════════════


class TestUserSemanticDifference:
    """Per §5.1: StandardMessage.user_id (never None) ≠ SessionKey.user_id (group=None)."""

    def test_group_chat_user_id_semantics(self):
        from src.l1_gateway.adapter import TelegramAdapter

        adapter = TelegramAdapter(role_id="work")
        msg = TelegramAdapter.normalize_group_message("alice_123", "-100", "hi")

        # StandardMessage.user_id is NEVER None
        assert msg.user_id == "alice_123"

        # SessionKey.user_id is None for group chats
        sk = adapter.build_session_key(msg, "group")
        assert sk.user_id is None

    def test_direct_chat_user_id_same(self):
        from src.l1_gateway.adapter import TelegramAdapter

        adapter = TelegramAdapter(role_id="work")
        msg = TelegramAdapter.normalize_direct_message("alice_123", "hi")

        sk = adapter.build_session_key(msg, "direct")
        assert sk.user_id == "alice_123"
