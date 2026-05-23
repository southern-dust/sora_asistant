"""Tests for L0 Registry — Agent tree operations and state management.

Tests follow the detailed design: docs/design/detailed/L0.detailed.md
Based on high-level design: docs/design/概要设计/L0-基础服务.md
"""

from __future__ import annotations

import asyncio
import json
import tempfile
from pathlib import Path, PurePosixPath

import pytest

from src.common.session_key import SessionKey
from src.common.enums import AgentType, AgentStatus, L0ErrorCode
from src.common.models import AgentNode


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


WS_ROOT = PurePosixPath("/tmp/test_workspace")


# ═══════════════════════════════════════════════════════════════════
# Fixtures
# ═══════════════════════════════════════════════════════════════════


@pytest.fixture
def registry():
    """Fresh in-memory L0Registry for each test."""
    from src.l0_base.registry import L0Registry

    return L0Registry(workspace_root=WS_ROOT)


# ═══════════════════════════════════════════════════════════════════
# Registration
# ═══════════════════════════════════════════════════════════════════


class TestRegisterAgent:
    """register_agent() — registration, parent tracking, workspace computation."""

    async def test_register_main_agent(self, registry):
        """MainAgent registers with None parent, workspace_path=None."""
        sk = _make_sk()
        node = await registry.register_agent(
            agent_id="main:abc",
            parent_agent_id=None,
            session_key=sk,
            agent_type=AgentType.MAIN,
            workspace_root=WS_ROOT,
        )
        assert node.agent_id == "main:abc"
        assert node.parent_agent_id is None
        assert node.session_key == sk
        assert node.agent_type == AgentType.MAIN
        assert node.status == AgentStatus.ACTIVE
        assert node.workspace_path is None
        assert node.children == set()

    async def test_register_plan_agent(self, registry):
        """PlanAgent registers under MainAgent, workspace_path computed."""
        sk = _make_sk()
        await registry.register_agent(
            "main:abc", None, sk, AgentType.MAIN, WS_ROOT
        )
        node = await registry.register_agent(
            "plan:abc:t1", "main:abc", sk, AgentType.PLAN, WS_ROOT
        )
        assert node.agent_type == AgentType.PLAN
        assert node.parent_agent_id == "main:abc"
        assert node.workspace_path is not None
        assert "plan:abc:t1" in str(node.workspace_path)

    async def test_register_sub_agent(self, registry):
        """Sub agent inherits parent PlanAgent's workspace_path."""
        sk = _make_sk()
        await registry.register_agent("main:abc", None, sk, AgentType.MAIN, WS_ROOT)
        plan = await registry.register_agent(
            "plan:abc:t1", "main:abc", sk, AgentType.PLAN, WS_ROOT
        )
        sub = await registry.register_agent(
            "sub:abc:t1:1", "plan:abc:t1", sk, AgentType.SUB, WS_ROOT
        )
        assert sub.agent_type == AgentType.SUB
        assert sub.workspace_path == plan.workspace_path
        assert sub.parent_agent_id == "plan:abc:t1"

    async def test_parent_children_tracking(self, registry):
        """Registering child adds to parent's children set."""
        sk = _make_sk()
        await registry.register_agent("main:abc", None, sk, AgentType.MAIN, WS_ROOT)
        await registry.register_agent(
            "plan:abc:t1", "main:abc", sk, AgentType.PLAN, WS_ROOT
        )
        parent = await registry.get_parent("plan:abc:t1")
        assert parent == "main:abc"

        agents = await registry.get_session_agents(sk)
        assert "plan:abc:t1" in agents

    async def test_depth_limit_v1_sub_under_sub_denied(self, registry):
        """v1 depth=1: SUB→SUB denied with STATUS_TRANSITION_DENIED."""
        sk = _make_sk()
        await registry.register_agent("main:abc", None, sk, AgentType.MAIN, WS_ROOT)
        await registry.register_agent(
            "plan:abc:t1", "main:abc", sk, AgentType.PLAN, WS_ROOT
        )
        await registry.register_agent(
            "sub:abc:t1:1", "plan:abc:t1", sk, AgentType.SUB, WS_ROOT
        )
        with pytest.raises(Exception) as exc:
            await registry.register_agent(
                "sub:abc:t1:2", "sub:abc:t1:1", sk, AgentType.SUB, WS_ROOT
            )
        assert "depth" in str(exc.value).lower() or "STATUS_TRANSITION_DENIED" in str(
            exc.value
        )

    async def test_duplicate_register_denied(self, registry):
        """Duplicate agent_id → ALREADY_EXISTS."""
        sk = _make_sk()
        await registry.register_agent("main:abc", None, sk, AgentType.MAIN, WS_ROOT)
        with pytest.raises(Exception) as exc:
            await registry.register_agent(
                "main:abc", None, sk, AgentType.MAIN, WS_ROOT
            )
        assert "ALREADY_EXISTS" in str(exc.value)

    async def test_parent_not_found(self, registry):
        """Registering with nonexistent parent → AGENT_NOT_FOUND."""
        sk = _make_sk()
        with pytest.raises(Exception) as exc:
            await registry.register_agent(
                "plan:orphan", "nonexistent", sk, AgentType.PLAN, WS_ROOT
            )
        assert "AGENT_NOT_FOUND" in str(exc.value)


# ═══════════════════════════════════════════════════════════════════
# Unregistration (cascade)
# ═══════════════════════════════════════════════════════════════════


class TestUnregisterAgent:
    """unregister_agent() — cascade deletion, cleanup."""

    async def test_unregister_leaf(self, registry):
        """Unregister a leaf SUB agent — only itself removed."""
        sk = _make_sk()
        await registry.register_agent("main:abc", None, sk, AgentType.MAIN, WS_ROOT)
        await registry.register_agent(
            "plan:abc:t1", "main:abc", sk, AgentType.PLAN, WS_ROOT
        )
        await registry.register_agent(
            "sub:abc:t1:1", "plan:abc:t1", sk, AgentType.SUB, WS_ROOT
        )
        await registry.unregister_agent("sub:abc:t1:1")
        assert await registry.get_parent("sub:abc:t1:1") is None

    async def test_unregister_cascade_subtree(self, registry):
        """Unregistering a PlanAgent cascades to all children."""
        sk = _make_sk()
        await registry.register_agent("main:abc", None, sk, AgentType.MAIN, WS_ROOT)
        await registry.register_agent(
            "plan:abc:t1", "main:abc", sk, AgentType.PLAN, WS_ROOT
        )
        await registry.register_agent(
            "sub:abc:t1:1", "plan:abc:t1", sk, AgentType.SUB, WS_ROOT
        )
        await registry.register_agent(
            "sub:abc:t1:2", "plan:abc:t1", sk, AgentType.SUB, WS_ROOT
        )
        await registry.unregister_agent("plan:abc:t1")
        # All children gone
        assert await registry.get_parent("sub:abc:t1:1") is None
        assert await registry.get_parent("sub:abc:t1:2") is None
        assert await registry.get_parent("plan:abc:t1") is None

    async def test_unregister_idempotent(self, registry):
        """Unregistering nonexistent agent is no-op."""
        await registry.unregister_agent("nonexistent")
        # No exception raised


# ═══════════════════════════════════════════════════════════════════
# Status management
# ═══════════════════════════════════════════════════════════════════


class TestAgentStatus:
    """update_agent_status() — status transitions and constraints."""

    async def test_update_status_transitions(self, registry):
        """Valid transitions: ACTIVE→PAUSED, PAUSED→ACTIVE, ACTIVE→TERMINATED."""
        sk = _make_sk()
        await registry.register_agent("main:abc", None, sk, AgentType.MAIN, WS_ROOT)

        # ACTIVE → PAUSED
        await registry.update_agent_status("main:abc", AgentStatus.PAUSED)
        assert await registry.get_agent_status("main:abc") == AgentStatus.PAUSED

        # PAUSED → ACTIVE
        await registry.update_agent_status("main:abc", AgentStatus.ACTIVE)
        assert await registry.get_agent_status("main:abc") == AgentStatus.ACTIVE

        # ACTIVE → TERMINATED
        await registry.update_agent_status("main:abc", AgentStatus.TERMINATED)
        assert await registry.get_agent_status("main:abc") == AgentStatus.TERMINATED

    async def test_terminated_cannot_transition(self, registry):
        """TERMINATED → any other status is DENIED."""
        sk = _make_sk()
        await registry.register_agent("main:abc", None, sk, AgentType.MAIN, WS_ROOT)
        await registry.update_agent_status("main:abc", AgentStatus.TERMINATED)

        with pytest.raises(Exception) as exc:
            await registry.update_agent_status("main:abc", AgentStatus.ACTIVE)
        assert "STATUS_TRANSITION_DENIED" in str(exc.value)

    async def test_get_agent_status_nonexistent(self, registry):
        """get_agent_status for nonexistent agent returns None."""
        assert await registry.get_agent_status("nonexistent") is None

    async def test_get_agent_status(self, registry):
        """get_agent_status returns current status."""
        sk = _make_sk()
        await registry.register_agent("main:abc", None, sk, AgentType.MAIN, WS_ROOT)
        assert await registry.get_agent_status("main:abc") == AgentStatus.ACTIVE


# ═══════════════════════════════════════════════════════════════════
# Queries
# ═══════════════════════════════════════════════════════════════════


class TestQueries:
    """get_parent, get_session_key, get_root_plan_agent, get_workspace_path."""

    async def test_get_parent(self, registry):
        sk = _make_sk()
        await registry.register_agent("main:abc", None, sk, AgentType.MAIN, WS_ROOT)
        await registry.register_agent(
            "plan:abc:t1", "main:abc", sk, AgentType.PLAN, WS_ROOT
        )
        assert await registry.get_parent("plan:abc:t1") == "main:abc"
        assert await registry.get_parent("main:abc") is None

    async def test_get_session_key(self, registry):
        sk = _make_sk()
        await registry.register_agent("main:abc", None, sk, AgentType.MAIN, WS_ROOT)
        result = await registry.get_session_key("main:abc")
        assert result == sk

    async def test_get_root_plan_agent(self, registry):
        sk = _make_sk()
        await registry.register_agent("main:abc", None, sk, AgentType.MAIN, WS_ROOT)
        await registry.register_agent(
            "plan:abc:t1", "main:abc", sk, AgentType.PLAN, WS_ROOT
        )
        await registry.register_agent(
            "sub:abc:t1:1", "plan:abc:t1", sk, AgentType.SUB, WS_ROOT
        )
        # sub → root plan = "plan:abc:t1"
        root = await registry.get_root_plan_agent("sub:abc:t1:1")
        assert root == "plan:abc:t1"
        # plan → root plan = itself
        root2 = await registry.get_root_plan_agent("plan:abc:t1")
        assert root2 == "plan:abc:t1"

    async def test_get_workspace_path(self, registry):
        sk = _make_sk()
        await registry.register_agent("main:abc", None, sk, AgentType.MAIN, WS_ROOT)
        plan = await registry.register_agent(
            "plan:abc:t1", "main:abc", sk, AgentType.PLAN, WS_ROOT
        )
        ws = await registry.get_workspace_path("plan:abc:t1")
        assert ws == plan.workspace_path

    async def test_get_workspace_path_main_is_none(self, registry):
        sk = _make_sk()
        await registry.register_agent("main:abc", None, sk, AgentType.MAIN, WS_ROOT)
        assert await registry.get_workspace_path("main:abc") is None


# ═══════════════════════════════════════════════════════════════════
# list_active_sessions
# ═══════════════════════════════════════════════════════════════════


class TestListActiveSessions:
    """list_active_sessions() — with ACTIVE/PAUSED filtering."""

    async def test_list_active_sessions(self, registry):
        sk = _make_sk()
        await registry.register_agent("main:abc", None, sk, AgentType.MAIN, WS_ROOT)
        sessions = await registry.list_active_sessions()
        assert sk in sessions

    async def test_list_exclude_paused(self, registry):
        sk_active = _make_sk(room_id="111")
        sk_paused = _make_sk(room_id="222")
        await registry.register_agent(
            "main:a", None, sk_active, AgentType.MAIN, WS_ROOT
        )
        await registry.register_agent(
            "main:b", None, sk_paused, AgentType.MAIN, WS_ROOT
        )
        await registry.update_agent_status("main:b", AgentStatus.PAUSED)

        all_sessions = await registry.list_active_sessions(include_paused=True)
        assert sk_active in all_sessions
        assert sk_paused in all_sessions

        active_only = await registry.list_active_sessions(include_paused=False)
        assert sk_active in active_only
        assert sk_paused not in active_only

    async def test_list_terminated_excluded(self, registry):
        sk = _make_sk()
        await registry.register_agent("main:abc", None, sk, AgentType.MAIN, WS_ROOT)
        await registry.update_agent_status("main:abc", AgentStatus.TERMINATED)
        sessions = await registry.list_active_sessions(include_paused=True)
        assert sk not in sessions


# ═══════════════════════════════════════════════════════════════════
# replace_parent
# ═══════════════════════════════════════════════════════════════════


class TestReplaceParent:
    """replace_parent() — AMEND override scenario."""

    async def test_replace_parent(self, registry):
        sk = _make_sk()
        await registry.register_agent("main:a", None, sk, AgentType.MAIN, WS_ROOT)
        await registry.register_agent("main:b", None, sk, AgentType.MAIN, WS_ROOT)
        await registry.register_agent(
            "plan:a:t1", "main:a", sk, AgentType.PLAN, WS_ROOT
        )

        # Move plan:a:t1 from main:a to main:b
        await registry.replace_parent("plan:a:t1", "main:b")
        assert await registry.get_parent("plan:a:t1") == "main:b"

    async def test_replace_parent_nonexistent_agent(self, registry):
        sk = _make_sk()
        await registry.register_agent("main:a", None, sk, AgentType.MAIN, WS_ROOT)
        with pytest.raises(Exception) as exc:
            await registry.replace_parent("nonexistent", "main:a")
        assert "AGENT_NOT_FOUND" in str(exc.value)

    async def test_replace_parent_nonexistent_new_parent(self, registry):
        sk = _make_sk()
        await registry.register_agent("main:a", None, sk, AgentType.MAIN, WS_ROOT)
        await registry.register_agent(
            "plan:a:t1", "main:a", sk, AgentType.PLAN, WS_ROOT
        )
        with pytest.raises(Exception) as exc:
            await registry.replace_parent("plan:a:t1", "nonexistent")
        assert "AGENT_NOT_FOUND" in str(exc.value)


# ═══════════════════════════════════════════════════════════════════
# Snapshot persistence
# ═══════════════════════════════════════════════════════════════════


class TestSnapshotPersistence:
    """JSON snapshot save/load roundtrip."""

    async def test_snapshot_roundtrip(self):
        """save → load restores all agent data."""
        from src.l0_base.registry import L0Registry

        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
            snap_path = Path(f.name)

        try:
            # Create registry, register agents, save
            reg1 = L0Registry(workspace_root=WS_ROOT, snapshot_path=snap_path)
            sk = _make_sk()
            await reg1.register_agent("main:abc", None, sk, AgentType.MAIN, WS_ROOT)
            await reg1.register_agent(
                "plan:abc:t1", "main:abc", sk, AgentType.PLAN, WS_ROOT
            )
            await reg1.register_agent(
                "sub:abc:t1:1", "plan:abc:t1", sk, AgentType.SUB, WS_ROOT
            )
            await reg1.save_snapshot()

            # Load into new registry
            reg2 = L0Registry(workspace_root=WS_ROOT, snapshot_path=snap_path)
            await reg2.load_snapshot()

            # Verify all agents restored
            assert await reg2.get_session_key("main:abc") == sk
            assert await reg2.get_parent("plan:abc:t1") == "main:abc"
            assert await reg2.get_parent("sub:abc:t1:1") == "plan:abc:t1"
            assert await reg2.get_agent_status("main:abc") == AgentStatus.ACTIVE
        finally:
            snap_path.unlink(missing_ok=True)

    async def test_snapshot_atomic_write(self):
        """Snapshot writes use .tmp file then rename — no partial writes."""
        from src.l0_base.registry import L0Registry

        snap_dir = Path(tempfile.mkdtemp())
        snap_path = snap_dir / "l0_snapshot.json"

        try:
            reg = L0Registry(workspace_root=WS_ROOT, snapshot_path=snap_path)
            sk = _make_sk()
            await reg.register_agent("main:abc", None, sk, AgentType.MAIN, WS_ROOT)
            await reg.save_snapshot()

            assert snap_path.exists()
            # .tmp should not exist after successful write
            tmp_files = list(snap_dir.glob("*.tmp"))
            assert len(tmp_files) == 0

            with open(snap_path) as f:
                data = json.load(f)
            assert "agents" in data
        finally:
            import shutil

            shutil.rmtree(snap_dir, ignore_errors=True)

    async def test_snapshot_empty_registry(self):
        """Loading from empty/nonexistent snapshot is no-op."""
        from src.l0_base.registry import L0Registry

        snap_path = Path(tempfile.mktemp(suffix=".json"))
        reg = L0Registry(workspace_root=WS_ROOT, snapshot_path=snap_path)
        await reg.load_snapshot()
        sessions = await reg.list_active_sessions()
        assert sessions == []


# ═══════════════════════════════════════════════════════════════════
# get_session_agents
# ═══════════════════════════════════════════════════════════════════


class TestGetSessionAgents:
    """get_session_agents() — lists all agents in a session."""

    async def test_get_session_agents(self, registry):
        sk = _make_sk()
        await registry.register_agent("main:abc", None, sk, AgentType.MAIN, WS_ROOT)
        await registry.register_agent(
            "plan:abc:t1", "main:abc", sk, AgentType.PLAN, WS_ROOT
        )
        agents = await registry.get_session_agents(sk)
        assert "main:abc" in agents
        assert "plan:abc:t1" in agents

    async def test_get_session_agents_empty(self, registry):
        sk = _make_sk()
        agents = await registry.get_session_agents(sk)
        assert agents == []
