"""Tests for L3 Execution Engine — ToolRegistry, SafetyInterceptor, Shell backend, ExecutionEngine.

Based on: docs/design/概要设计/L3-安全执行引擎.md
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path, PurePosixPath

import pytest

from src.common.session_key import SessionKey
from src.common.enums import AgentType, AgentStatus
from src.l3_executor.types import (
    ActionRequest,
    ConfirmationToken,
    ToolDef,
)


def _make_sk() -> SessionKey:
    return SessionKey(
        adapter_name="telegram",
        room_id="123",
        sub_room=None,
        user_id="123",
        role_id="work_assistant",
        type="direct",
    )


# ═══════════════════════════════════════════════════════════════════
# ToolRegistry
# ═══════════════════════════════════════════════════════════════════


class TestToolRegistry:
    """ToolRegistry: registration, lookup, danger levels, provider format."""

    def test_register_and_find(self):
        from src.l3_executor.registry import ToolRegistry

        reg = ToolRegistry()
        tool = reg.find("file_read_with_hash")
        assert tool is not None
        assert tool.name == "file_read_with_hash"
        assert tool.backend == "shell"
        assert tool.danger_level == "low"

    def test_eleven_builtin_tools(self):
        from src.l3_executor.registry import ToolRegistry

        reg = ToolRegistry()
        tools = reg.list_all()
        assert len(tools) == 11

    def test_find_nonexistent(self):
        from src.l3_executor.registry import ToolRegistry

        reg = ToolRegistry()
        assert reg.find("nonexistent_tool") is None

    def test_filter_by_backend(self):
        from src.l3_executor.registry import ToolRegistry

        reg = ToolRegistry()
        shell_tools = reg.filter_by_backend("shell")
        assert len(shell_tools) == 11

    def test_is_denied(self):
        from src.l3_executor.registry import ToolRegistry

        reg = ToolRegistry()
        assert not reg.is_denied("file_read_with_hash")
        assert not reg.is_denied("nonexistent")

        # Register a denied tool
        denied = ToolDef(
            name="dangerous_tool",
            description="denied",
            backend="shell",
            danger_level="denied",
        )
        reg.register(denied)
        assert reg.is_denied("dangerous_tool")

    def test_needs_confirmation_high(self):
        from src.l3_executor.registry import ToolRegistry

        reg = ToolRegistry()
        assert reg.needs_confirmation("file_write")  # high
        assert reg.needs_confirmation("file_delete")  # high

    def test_needs_confirmation_medium(self):
        from src.l3_executor.registry import ToolRegistry

        reg = ToolRegistry()
        assert reg.needs_confirmation("file_edit")  # medium

    def test_no_confirmation_none_low(self):
        from src.l3_executor.registry import ToolRegistry

        reg = ToolRegistry()
        assert not reg.needs_confirmation("glob_list")  # none
        assert not reg.needs_confirmation("file_read_with_hash")  # low

    def test_to_provider_format(self):
        from src.l3_executor.registry import ToolRegistry

        reg = ToolRegistry()
        # Register a denied tool too
        denied = ToolDef(
            name="denied_tool",
            description="should be skipped",
            backend="shell",
            danger_level="denied",
        )
        reg.register(denied)

        tools = reg.to_provider_format(provider="openai", skip_denied=True)
        assert len(tools) == 11  # denied tool skipped
        assert tools[0]["type"] == "function"
        assert "name" in tools[0]["function"]


# ═══════════════════════════════════════════════════════════════════
# SafetyInterceptor
# ═══════════════════════════════════════════════════════════════════


class TestSafetyInterceptor:
    """SafetyInterceptor: tool validation, danger level checks, path checks."""

    def test_validate_tool_valid(self):
        from src.l3_executor.registry import ToolRegistry, SafetyInterceptor

        si = SafetyInterceptor(ToolRegistry())
        assert si.validate_tool("file_read_with_hash") is None

    def test_validate_tool_not_found(self):
        from src.l3_executor.registry import ToolRegistry, SafetyInterceptor

        si = SafetyInterceptor(ToolRegistry())
        err = si.validate_tool("bad_tool")
        assert err is not None
        assert "not found" in err

    def test_validate_tool_denied(self):
        from src.l3_executor.registry import ToolRegistry, SafetyInterceptor, ToolDef

        reg = ToolRegistry()
        reg.register(ToolDef(name="blocked", description="nope", backend="shell", danger_level="denied"))
        si = SafetyInterceptor(reg)
        err = si.validate_tool("blocked")
        assert err is not None
        assert "denied" in err

    def test_check_danger_low_no_confirm(self):
        from src.l3_executor.registry import ToolRegistry, SafetyInterceptor

        si = SafetyInterceptor(ToolRegistry())
        needs, reason = si.check_danger_level("file_read_with_hash")
        assert not needs

    def test_check_danger_high_needs_confirm(self):
        from src.l3_executor.registry import ToolRegistry, SafetyInterceptor

        si = SafetyInterceptor(ToolRegistry())
        needs, reason = si.check_danger_level("file_write")
        assert needs
        assert "high" in reason

    def test_check_danger_high_with_valid_token(self):
        from src.l3_executor.registry import ToolRegistry, SafetyInterceptor

        import time

        si = SafetyInterceptor(ToolRegistry())
        token = ConfirmationToken(
            action_id="act-1",
            issued_at=time.time(),
            expires_at=time.time() + 300,
            session_key=_make_sk(),
        )
        needs, reason = si.check_danger_level("file_write", token)
        assert not needs

    def test_check_danger_high_with_expired_token(self):
        from src.l3_executor.registry import ToolRegistry, SafetyInterceptor

        import time

        si = SafetyInterceptor(ToolRegistry())
        token = ConfirmationToken(
            action_id="act-1",
            issued_at=time.time() - 500,
            expires_at=time.time() - 100,  # expired
            session_key=_make_sk(),
        )
        needs, reason = si.check_danger_level("file_write", token)
        assert needs

    def test_validate_path_in_workspace(self):
        from src.l3_executor.registry import SafetyInterceptor, ToolRegistry

        si = SafetyInterceptor(ToolRegistry())
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "workspace"
            ws.mkdir()
            (ws / "subdir").mkdir()
            (ws / "file.txt").write_text("hello")

            assert si.validate_path_in_workspace("file.txt", str(ws))
            assert si.validate_path_in_workspace("subdir", str(ws))
            # Path outside workspace should fail
            assert not si.validate_path_in_workspace("../../etc/passwd", str(ws))


# ═══════════════════════════════════════════════════════════════════
# Shell backend (11 tools)
# ═══════════════════════════════════════════════════════════════════


class TestShellBackend:
    """Shell backend: execute the 11 built-in tools."""

    @pytest.fixture
    def ws(self):
        with tempfile.TemporaryDirectory() as tmp:
            wp = Path(tmp)
            (wp / "subdir").mkdir()
            (wp / "test.txt").write_text("hello world\nfoo bar\nbaz qux\n")
            (wp / "data.json").write_text('{"key": "value"}')
            yield PurePosixPath(tmp)

    async def test_file_read_with_hash(self, ws):
        from src.l3_executor.shell_backend import execute_shell
        from src.l3_executor.types import ActionRequest

        req = ActionRequest(
            action_id="a1",
            backend="shell",
            shell_tool="file_read_with_hash",
            params={"path": "test.txt"},
            agent_id="agent_1",
        )
        result = await execute_shell(req, ws, _make_sk())
        assert result.status == "success"
        assert "hello world" in result.result["content"]
        assert "hash" in result.result

    async def test_file_write(self, ws):
        from src.l3_executor.shell_backend import execute_shell
        from src.l3_executor.types import ActionRequest

        req = ActionRequest(
            action_id="a2",
            backend="shell",
            shell_tool="file_write",
            params={"path": "new_file.txt", "content": "brand new content"},
            agent_id="agent_1",
        )
        result = await execute_shell(req, ws, _make_sk())
        assert result.status == "success"
        assert result.result["bytes_written"] > 0
        assert (Path(str(ws)) / "new_file.txt").read_text() == "brand new content"

    async def test_file_append(self, ws):
        from src.l3_executor.shell_backend import execute_shell
        from src.l3_executor.types import ActionRequest

        req = ActionRequest(
            action_id="a3",
            backend="shell",
            shell_tool="file_append",
            params={"path": "test.txt", "content": "\nappended line"},
            agent_id="agent_1",
        )
        result = await execute_shell(req, ws, _make_sk())
        assert result.status == "success"
        content = (Path(str(ws)) / "test.txt").read_text()
        assert "appended line" in content

    async def test_file_edit(self, ws):
        from src.l3_executor.shell_backend import execute_shell
        from src.l3_executor.types import ActionRequest

        req = ActionRequest(
            action_id="a4",
            backend="shell",
            shell_tool="file_edit",
            params={"path": "test.txt", "old_string": "hello world", "new_string": "HELLO WORLD"},
            agent_id="agent_1",
        )
        result = await execute_shell(req, ws, _make_sk())
        assert result.status == "success"
        assert result.result["replaced"] is True
        content = (Path(str(ws)) / "test.txt").read_text()
        assert "HELLO WORLD" in content

    async def test_grep_search(self, ws):
        from src.l3_executor.shell_backend import execute_shell
        from src.l3_executor.types import ActionRequest

        req = ActionRequest(
            action_id="a5",
            backend="shell",
            shell_tool="grep_search",
            params={"pattern": "foo", "path": "test.txt"},
            agent_id="agent_1",
        )
        result = await execute_shell(req, ws, _make_sk())
        assert result.status == "success"
        assert result.result["count"] >= 1
        assert any("foo" in m["content"] for m in result.result["matches"])

    async def test_glob_list(self, ws):
        from src.l3_executor.shell_backend import execute_shell
        from src.l3_executor.types import ActionRequest

        req = ActionRequest(
            action_id="a6",
            backend="shell",
            shell_tool="glob_list",
            params={"pattern": "*.txt"},
            agent_id="agent_1",
        )
        result = await execute_shell(req, ws, _make_sk())
        assert result.status == "success"
        assert "test.txt" in result.result["files"]

    async def test_file_delete(self, ws):
        from src.l3_executor.shell_backend import execute_shell
        from src.l3_executor.types import ActionRequest

        (Path(str(ws)) / "to_delete.txt").write_text("delete me")
        req = ActionRequest(
            action_id="a7",
            backend="shell",
            shell_tool="file_delete",
            params={"path": "to_delete.txt"},
            agent_id="agent_1",
        )
        result = await execute_shell(req, ws, _make_sk())
        assert result.status == "success"
        assert not (Path(str(ws)) / "to_delete.txt").exists()

    async def test_file_move(self, ws):
        from src.l3_executor.shell_backend import execute_shell
        from src.l3_executor.types import ActionRequest

        req = ActionRequest(
            action_id="a8",
            backend="shell",
            shell_tool="file_move",
            params={"source": "test.txt", "dest": "subdir/moved.txt"},
            agent_id="agent_1",
        )
        result = await execute_shell(req, ws, _make_sk())
        assert result.status == "success"
        assert not (Path(str(ws)) / "test.txt").exists()
        assert (Path(str(ws)) / "subdir" / "moved.txt").exists()

    async def test_mkdir(self, ws):
        from src.l3_executor.shell_backend import execute_shell
        from src.l3_executor.types import ActionRequest

        req = ActionRequest(
            action_id="a9",
            backend="shell",
            shell_tool="mkdir",
            params={"path": "new_dir/nested"},
            agent_id="agent_1",
        )
        result = await execute_shell(req, ws, _make_sk())
        assert result.status == "success"
        assert (Path(str(ws)) / "new_dir" / "nested").is_dir()

    async def test_file_stat(self, ws):
        from src.l3_executor.shell_backend import execute_shell
        from src.l3_executor.types import ActionRequest

        req = ActionRequest(
            action_id="a10",
            backend="shell",
            shell_tool="file_stat",
            params={"path": "test.txt"},
            agent_id="agent_1",
        )
        result = await execute_shell(req, ws, _make_sk())
        assert result.status == "success"
        assert result.result["is_file"] is True
        assert result.result["size"] > 0

    async def test_tree_list(self, ws):
        from src.l3_executor.shell_backend import execute_shell
        from src.l3_executor.types import ActionRequest

        req = ActionRequest(
            action_id="a11",
            backend="shell",
            shell_tool="tree_list",
            params={"path": "."},
            agent_id="agent_1",
        )
        result = await execute_shell(req, ws, _make_sk())
        assert result.status == "success"
        # Should find subdir and files
        assert result.result["count"] >= 3  # test.txt, data.json, subdir

    async def test_permission_denied_outside_workspace(self, ws):
        from src.l3_executor.shell_backend import execute_shell
        from src.l3_executor.types import ActionRequest

        req = ActionRequest(
            action_id="a12",
            backend="shell",
            shell_tool="file_read_with_hash",
            params={"path": "../../etc/passwd"},
            agent_id="agent_1",
        )
        result = await execute_shell(req, ws, _make_sk())
        assert result.status == "failure"
        assert result.error_code is not None

    async def test_file_read_not_found(self, ws):
        from src.l3_executor.shell_backend import execute_shell
        from src.l3_executor.types import ActionRequest

        req = ActionRequest(
            action_id="a13",
            backend="shell",
            shell_tool="file_read_with_hash",
            params={"path": "nonexistent.txt"},
            agent_id="agent_1",
        )
        result = await execute_shell(req, ws, _make_sk())
        assert result.status == "failure"


# ═══════════════════════════════════════════════════════════════════
# ExecutionEngine
# ═══════════════════════════════════════════════════════════════════


class TestExecutionEngine:
    """ExecutionEngine: execute pipeline with safety, L0 checks, confirmation."""

    async def test_execute_success(self):
        from src.l3_executor.engine import ExecutionEngine
        from src.l3_executor.types import ActionRequest

        with tempfile.TemporaryDirectory() as tmp:
            engine = ExecutionEngine(workspace_root=PurePosixPath(tmp))
            req = ActionRequest(
                action_id="act-1",
                backend="shell",
                shell_tool="file_stat",
                params={"path": "."},
                agent_id="agent_1",
            )
            result = await engine.execute(req)
            assert result.status == "success"

    async def test_execute_confirm_required(self):
        from src.l3_executor.engine import ExecutionEngine
        from src.l3_executor.types import ActionRequest

        with tempfile.TemporaryDirectory() as tmp:
            engine = ExecutionEngine(workspace_root=PurePosixPath(tmp))
            req = ActionRequest(
                action_id="act-2",
                backend="shell",
                shell_tool="file_write",
                params={"path": "test.txt", "content": "data"},
                agent_id="agent_1",
            )
            result = await engine.execute(req)
            assert result.status == "confirm_required"
            assert result.confirm_info is not None
            assert result.confirm_info.tool_name == "file_write"

    async def test_execute_with_confirmation_token(self):
        from src.l3_executor.engine import ExecutionEngine
        from src.l3_executor.types import ActionRequest

        import time

        with tempfile.TemporaryDirectory() as tmp:
            engine = ExecutionEngine(workspace_root=PurePosixPath(tmp))
            req = ActionRequest(
                action_id="act-3",
                backend="shell",
                shell_tool="file_write",
                params={"path": "test.txt", "content": "confirmed write"},
                agent_id="agent_1",
                confirmation=ConfirmationToken(
                    action_id="act-3",
                    issued_at=time.time(),
                    expires_at=time.time() + 300,
                    session_key=_make_sk(),
                ),
            )
            result = await engine.execute(req)
            assert result.status == "success"

    async def test_execute_nonexistent_tool(self):
        from src.l3_executor.engine import ExecutionEngine
        from src.l3_executor.types import ActionRequest

        engine = ExecutionEngine()
        req = ActionRequest(
            action_id="act-4",
            backend="shell",
            shell_tool="nonexistent_tool",
            params={},
            agent_id="agent_1",
        )
        result = await engine.execute(req)
        assert result.status == "failure"
        assert result.error_code is not None

    async def test_execute_low_danger_no_confirm(self):
        from src.l3_executor.engine import ExecutionEngine
        from src.l3_executor.types import ActionRequest

        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "hello.txt").write_text("hi")
            engine = ExecutionEngine(workspace_root=PurePosixPath(tmp))
            req = ActionRequest(
                action_id="act-5",
                backend="shell",
                shell_tool="file_read_with_hash",
                params={"path": "hello.txt"},
                agent_id="agent_1",
            )
            result = await engine.execute(req)
            assert result.status == "success"
            assert "hi" in result.result.get("content", "")

    async def test_get_capabilities(self):
        from src.l3_executor.engine import ExecutionEngine

        engine = ExecutionEngine()
        caps = await engine.get_capabilities()
        tools = caps.list_all()
        assert len(tools) == 11

    async def test_execute_with_l0_terminated_agent(self):
        """When L0 reports agent as TERMINATED, execution is denied."""
        from src.l3_executor.engine import ExecutionEngine
        from src.l3_executor.types import ActionRequest
        from src.common.models import AgentNode

        # Create an L0 registry with a terminated agent
        from src.l0_base.registry import L0Registry

        with tempfile.TemporaryDirectory() as tmp:
            l0 = L0Registry(workspace_root=PurePosixPath(tmp))
            sk = _make_sk()
            await l0.register_agent("agent_dead", None, sk, AgentType.MAIN, PurePosixPath(tmp))
            await l0.update_agent_status("agent_dead", AgentStatus.TERMINATED)

            engine = ExecutionEngine(l0_registry=l0, workspace_root=PurePosixPath(tmp))
            req = ActionRequest(
                action_id="act-dead",
                backend="shell",
                shell_tool="file_stat",
                params={"path": "."},
                agent_id="agent_dead",
            )
            result = await engine.execute(req)
            assert result.status == "failure"
            assert "TERMINATED" in str(result.error)
