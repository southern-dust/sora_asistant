"""Tests for common types: SessionKey serialization, enums, base models."""

from __future__ import annotations

import pytest
from pathlib import PurePosixPath

from src.common.session_key import SessionKey
from src.common.enums import (
    AgentType,
    AgentStatus,
    TaskStatus,
    TaskType,
    L0ErrorCode,
    L2ErrorCode,
    L3ErrorCode,
    L4ErrorCode,
)
from src.common.models import AgentNode, MemoryFragment, StandardMessage, Attachment
from src.common.models import SendResult, Target, MessageContent


class TestSessionKey:
    """SessionKey 6-field model and serialization (per 关于session_key的模型.md §1-2)."""

    def test_six_field_construction(self):
        """SessionKey accepts all 6 fields."""
        sk = SessionKey(
            adapter_name="telegram",
            room_id="-100123",
            sub_room=None,
            user_id=None,
            role_id="work_assistant",
            type="group",
        )
        assert sk.adapter_name == "telegram"
        assert sk.room_id == "-100123"
        assert sk.sub_room is None
        assert sk.user_id is None
        assert sk.role_id == "work_assistant"
        assert sk.type == "group"

    def test_frozen_dataclass(self):
        """SessionKey is immutable."""
        sk = SessionKey("telegram", "123", None, "123", "work", "direct")
        with pytest.raises(Exception):
            sk.role_id = "other"  # type: ignore[misc]

    def test_to_path_direct_chat(self):
        """to_path() for direct chat returns correct PurePosixPath."""
        sk = SessionKey("telegram", "12345", None, "12345", "work_assistant", "direct")
        result = sk.to_path()
        assert isinstance(result, PurePosixPath)
        assert str(result) == "telegram/12345/_/12345/work_assistant/direct"

    def test_to_path_group_chat(self):
        """to_path() for group chat with None fields encodes as _."""
        sk = SessionKey("telegram", "-100123", None, None, "work_assistant", "group")
        result = sk.to_path()
        assert str(result) == "telegram/-100123/_/_/work_assistant/group"

    def test_to_path_with_topic(self):
        """to_path() for Telegram topic includes sub_room."""
        sk = SessionKey("telegram", "-100123", "topic1", None, "work_assistant", "topic")
        result = sk.to_path()
        assert str(result) == "telegram/-100123/topic1/_/work_assistant/topic"

    def test_to_path_discord_channel(self):
        """to_path() for Discord channel."""
        sk = SessionKey("discord", "guild_111", "channel_222", None, "game_helper", "channel")
        result = sk.to_path()
        assert str(result) == "discord/guild_111/channel_222/_/game_helper/channel"

    def test_to_path_special_characters(self):
        """to_path() URL-encodes special characters."""
        sk = SessionKey("telegram", "my bot#1", None, "test user", "my_role", "direct")
        result = str(sk.to_path())
        # space → %20, # → %23
        assert "my%20bot%231" in result
        assert "test%20user" in result

    def test_to_key_flat_format(self):
        """to_key() uses ':' separator."""
        sk = SessionKey("telegram", "-100123", None, None, "work", "group")
        result = sk.to_key()
        assert result == "telegram:-100123:_:_:work:group"
        assert ":" in result
        assert "/" not in result

    def test_to_key_direct_chat(self):
        """to_key() for direct chat."""
        sk = SessionKey("telegram", "12345", None, "12345", "work_assistant", "direct")
        result = sk.to_key()
        assert result == "telegram:12345:_:12345:work_assistant:direct"

    def test_to_path_vs_to_key_different_separators(self):
        """to_path() uses /, to_key() uses :."""
        sk = SessionKey("telegram", "123", None, "123", "work", "direct")
        path = sk.to_path()
        key = sk.to_key()
        assert "/" in str(path)
        assert ":" in key
        assert str(path).replace("/", ":") == key

    def test_repr(self):
        """__repr__ includes to_key() output."""
        sk = SessionKey("telegram", "123", None, "123", "work", "direct")
        r = repr(sk)
        assert "SessionKey" in r
        assert "telegram:123:_:123:work:direct" in r


class TestEnums:
    """Enum definitions — all type/status fields must use Enum, never bare str (P15)."""

    def test_agent_type_values(self):
        assert AgentType.MAIN.value == "main"
        assert AgentType.PLAN.value == "plan"
        assert AgentType.SUB.value == "sub"

    def test_agent_status_values(self):
        assert AgentStatus.ACTIVE.value == "active"
        assert AgentStatus.PAUSED.value == "paused"
        assert AgentStatus.TERMINATED.value == "terminated"

    def test_task_status_values(self):
        assert TaskStatus.PENDING.value == "pending"
        assert TaskStatus.RUNNING.value == "running"
        assert TaskStatus.INTERRUPTING.value == "interrupting"
        assert TaskStatus.PAUSED.value == "paused"
        assert TaskStatus.COMPLETED.value == "completed"
        assert TaskStatus.CANCELLED.value == "cancelled"
        assert TaskStatus.FAILED.value == "failed"

    def test_task_type_is_str_enum(self):
        """TaskType is str Enum — .value must match L6 task_regret_defaults keys."""
        assert isinstance(TaskType.TASK_SEARCH.value, str)
        assert TaskType.TASK_SEARCH.value == "search"
        assert TaskType.TASK_PAYMENT.value == "payment"

    def test_l0_error_code_prefix(self):
        """L0ErrorCode values follow L{layer}_{module}_{name} convention."""
        assert L0ErrorCode.AGENT_NOT_FOUND.value.startswith("L0_REG_")
        assert L0ErrorCode.STATUS_TRANSITION_DENIED.value.startswith("L0_REG_")

    def test_l2_error_code_prefix(self):
        assert L2ErrorCode.AGENT_DEPTH_EXCEEDED.value.startswith("L2_")

    def test_l3_error_code_prefix(self):
        assert L3ErrorCode.EXEC_TIMEOUT.value.startswith("L3_")
        assert L3ErrorCode.PERM_DENIED.value.startswith("L3_")

    def test_l4_error_code_prefix(self):
        assert L4ErrorCode.MEMORY_WRITE_FAILED.value.startswith("L4_")


class TestModels:
    """Base data models — construction and field defaults."""

    def test_agent_node_construction(self):
        sk = SessionKey("telegram", "123", None, "123", "work", "direct")
        node = AgentNode(
            agent_id="main:abc",
            parent_agent_id=None,
            session_key=sk,
            agent_type=AgentType.MAIN,
            status=AgentStatus.ACTIVE,
            workspace_path=None,
        )
        assert node.agent_id == "main:abc"
        assert node.parent_agent_id is None
        assert node.agent_type == AgentType.MAIN
        assert node.status == AgentStatus.ACTIVE
        assert node.workspace_path is None
        assert node.children == set()

    def test_agent_node_children_default(self):
        sk = SessionKey("telegram", "123", None, "123", "work", "direct")
        node = AgentNode(
            agent_id="plan:abc:t1",
            parent_agent_id="main:abc",
            session_key=sk,
            agent_type=AgentType.PLAN,
            status=AgentStatus.ACTIVE,
            workspace_path=PurePosixPath("/ws/sessions/telegram/123/_/123/work/direct/runtimes/plans/plan:abc:t1"),
        )
        assert node.children == set()

    def test_agent_node_to_dict_roundtrip(self):
        """to_dict() → from_dict() preserves all fields."""
        sk = SessionKey("telegram", "123", None, "123", "work", "direct")
        node = AgentNode(
            agent_id="plan:abc:t1",
            parent_agent_id="main:abc",
            session_key=sk,
            agent_type=AgentType.PLAN,
            status=AgentStatus.ACTIVE,
            workspace_path=PurePosixPath("/ws/sessions/telegram/123/_/123/work/direct/runtimes/plans/plan:abc:t1"),
            children={"sub:abc:t1:1"},
        )
        d = node.to_dict()
        restored = AgentNode.from_dict(d, sk)
        assert restored.agent_id == node.agent_id
        assert restored.parent_agent_id == node.parent_agent_id
        assert restored.agent_type == node.agent_type
        assert restored.status == node.status
        assert restored.workspace_path == node.workspace_path
        assert restored.children == node.children

    def test_memory_fragment_construction(self):
        from datetime import datetime
        sk = SessionKey("telegram", "123", None, "123", "work", "direct")
        now = datetime.now()
        mf = MemoryFragment(
            fragment_id="f1",
            author_id="user_123",
            session_key=sk,
            content="Hello",
            timestamp=now,
        )
        assert mf.fragment_id == "f1"
        assert mf.author_id == "user_123"
        assert mf.fragment_type == "message"
        assert mf.embedding is None

    def test_standard_message_construction(self):
        msg = StandardMessage(
            adapter_name="telegram",
            message_id="msg_1",
            timestamp=1716300000.0,
            trace_id="trace-001",
            user_id="user_123",
            text="Hello world",
        )
        assert msg.adapter_name == "telegram"
        assert msg.user_id == "user_123"
        assert msg.text == "Hello world"
        assert msg.source == "user"
        assert msg.attachments == []

    def test_send_result_success(self):
        sr = SendResult(success=True, message_id="plat_msg_1")
        assert sr.success
        assert sr.message_id == "plat_msg_1"
        assert sr.error is None

    def test_send_result_failure(self):
        sr = SendResult(success=False, error="rate_limited", retry_after=5.0)
        assert not sr.success
        assert sr.error == "rate_limited"
        assert sr.retry_after == 5.0
