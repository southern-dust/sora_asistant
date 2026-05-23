"""L3 Execution Engine — main entry point for tool execution.

Design: docs/design/概要设计/L3-安全执行引擎.md §3
"""

from __future__ import annotations

import logging
import time
from pathlib import PurePosixPath

from .types import (
    ActionRequest,
    ActionResult,
    ConfirmInfo,
    ConfirmationToken,
    FileReadResult,
)
from .registry import ToolRegistry, SafetyInterceptor
from .shell_backend import execute_shell
from src.common.enums import AgentStatus, L3ErrorCode
from src.common.session_key import SessionKey

logger = logging.getLogger(__name__)

CONFIRMATION_TOKEN_TTL = 300  # 5 minutes


class ExecutionEngine:
    """L3 execution engine — receives ActionRequests and dispatches to backends.

    Pre-execution flow (per §3.1):
      1. L0.get_agent_status → TERMINATED? → deny
      2. L0.get_session_key → SessionKey
      3. L0.get_workspace_path → PurePosixPath
      4. Safety check: tool exists, not denied
      5. Danger level check: need confirmation?
      6. Dispatch to backend

    v1 scope: Shell backend with 11 built-in tools. MCP/Python stubbed.
    """

    def __init__(
        self,
        l0_registry: "L0Registry | None" = None,  # type: ignore[name-defined]
        tool_registry: ToolRegistry | None = None,
        workspace_root: PurePosixPath | None = None,
    ) -> None:
        self._l0 = l0_registry
        self._tool_registry = tool_registry or ToolRegistry()
        self._safety = SafetyInterceptor(self._tool_registry)
        self._workspace_root = workspace_root or PurePosixPath("/tmp/sora_workspace")

    # ═══════════════════════════════════════════════════════════════
    # Main API
    # ═══════════════════════════════════════════════════════════════

    async def execute(self, request: ActionRequest) -> ActionResult:
        """Execute an action request.

        Full pre-execution pipeline with L0 checks (if L0 available).
        """
        agent_id = request.agent_id

        # ── Pre-execution: L0 checks ──
        if self._l0 is not None:
            status = await self._l0.get_agent_status(agent_id)
            if status == AgentStatus.TERMINATED:
                return ActionResult(
                    action_id=request.action_id,
                    status="failure",
                    error=f"Agent '{agent_id}' is TERMINATED",
                    error_code=L3ErrorCode.PERM_DENIED,
                )

            # Get workspace path from L0
            ws_path = await self._l0.get_workspace_path(agent_id)
            if ws_path is not None:
                workspace_path = ws_path
            else:
                workspace_path = self._workspace_root
        else:
            workspace_path = self._workspace_root

        # ── Safety: validate tool ──
        tool_name = request.shell_tool or request.python_function or request.mcp_tool
        if not tool_name:
            # Try shell free mode
            if request.shell_command:
                tool_name = "shell_free_mode"
            elif request.python_code:
                tool_name = "python_free_mode"
            else:
                return ActionResult(
                    action_id=request.action_id,
                    status="failure",
                    error="No tool specified in request",
                    error_code=L3ErrorCode.TOOL_NOT_FOUND,
                )

        error = self._safety.validate_tool(tool_name)
        if error:
            return ActionResult(
                action_id=request.action_id,
                status="failure",
                error=error,
                error_code=L3ErrorCode.TOOL_NOT_FOUND,
            )

        # ── Danger level: check confirmation ──
        needs_confirm, confirm_reason = self._safety.check_danger_level(
            tool_name, request.confirmation
        )
        if needs_confirm:
            # Issue confirmation token
            session_key = await self._get_session_key(agent_id)
            token = ConfirmationToken(
                action_id=request.action_id,
                issued_at=time.time(),
                expires_at=time.time() + CONFIRMATION_TOKEN_TTL,
                session_key=session_key or SessionKey(
                    adapter_name="unknown",
                    room_id="unknown",
                    sub_room=None,
                    user_id=None,
                    role_id="unknown",
                    type="direct",
                ),
            )
            return ActionResult(
                action_id=request.action_id,
                status="confirm_required",
                confirm_info=ConfirmInfo(
                    action_description=f"Execute tool '{tool_name}'",
                    danger_level=self._tool_registry.get_danger_level(tool_name) or "medium",
                    confirmation_token=token,
                    tool_name=tool_name,
                ),
            )

        # ── Dispatch to backend ──
        session_key = await self._get_session_key(agent_id)
        sk = session_key or SessionKey(
            adapter_name="unknown",
            room_id="unknown",
            sub_room=None,
            user_id=None,
            role_id="unknown",
            type="direct",
        )

        if request.backend == "shell":
            return await execute_shell(request, workspace_path, sk)
        elif request.backend == "mcp":
            return ActionResult(
                action_id=request.action_id,
                status="failure",
                error="MCP backend not implemented in v1",
                error_code=L3ErrorCode.EXEC_FAILED,
            )
        elif request.backend == "python":
            return ActionResult(
                action_id=request.action_id,
                status="failure",
                error="Python backend not implemented in v1",
                error_code=L3ErrorCode.EXEC_FAILED,
            )
        else:
            return ActionResult(
                action_id=request.action_id,
                status="failure",
                error=f"Unknown backend: {request.backend}",
                error_code=L3ErrorCode.EXEC_FAILED,
            )

    async def get_capabilities(self) -> ToolRegistry:
        """Return the tool registry (for PlanAgent to discover tools)."""
        return self._tool_registry

    async def cancel(self, execution_id: str) -> bool:
        """Cancel an in-flight execution. v1 stub."""
        logger.info("Cancel requested for execution_id=%s (stub)", execution_id)
        return True

    async def read_file(self, agent_id: str, path: str) -> FileReadResult:
        """L3 internal: read file and register in OCC read-set. v1 stub."""
        import hashlib

        from pathlib import Path

        file_path = Path(path)
        content = file_path.read_text() if file_path.exists() else ""
        sha = hashlib.sha256(content.encode()).hexdigest()[:16]
        return FileReadResult(content=content, path=path, version=1, content_hash=sha)

    async def release_agent(self, agent_id: str) -> None:
        """Clean up agent's execution context (read-set, locks). v1 stub."""
        logger.debug("Release agent context: %s", agent_id)

    # ── Internal ──

    async def _get_session_key(self, agent_id: str) -> SessionKey | None:
        if self._l0 is not None:
            return await self._l0.get_session_key(agent_id)
        return None
