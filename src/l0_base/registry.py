"""L0 Registry — Agent tree registration center.

Single-process in-memory implementation with JSON snapshot persistence.
Multi-process UDS+JSON IPC deferred to post-MVP.

Design: docs/design/概要设计/L0-基础服务.md
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from pathlib import Path, PurePosixPath

from src.common.session_key import SessionKey
from src.common.enums import AgentType, AgentStatus, L0ErrorCode
from src.common.models import AgentNode

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════
# Exception types
# ═══════════════════════════════════════════════════════════════════


class L0RegistryError(Exception):
    """Base exception for L0 Registry operations."""

    def __init__(self, code: L0ErrorCode, message: str):
        self.code = code
        self.message = message
        super().__init__(f"[{code.value}] {message}")


# ═══════════════════════════════════════════════════════════════════
# Registry implementation
# ═══════════════════════════════════════════════════════════════════


class L0Registry:
    """Global agent relationship registry.

    Single-process: direct in-memory storage.
    Multi-process (post-MVP): UDS + JSON frames.

    State machine (AgentStatus): ACTIVE ↔ PAUSED → TERMINATED (terminal).
    """

    def __init__(
        self,
        workspace_root: PurePosixPath,
        snapshot_path: Path | None = None,
    ) -> None:
        self._workspace_root = workspace_root
        self._snapshot_path = snapshot_path or Path.home() / ".assistant" / "l0_snapshot.json"

        # Core storage
        self._agents: dict[str, AgentNode] = {}
        self._session_roots: dict[str, str] = {}  # to_key() → root agent_id

        # Write serialization
        self._lock = asyncio.Lock()

        # Debounce snapshot persistence
        self._dirty: bool = False
        self._save_task: asyncio.Task | None = None

    # ═══════════════════════════════════════════════════════════════
    # Registration / Unregistration
    # ═══════════════════════════════════════════════════════════════

    async def register_agent(
        self,
        agent_id: str,
        parent_agent_id: str | None,
        session_key: SessionKey,
        agent_type: AgentType,
        workspace_root: PurePosixPath,
    ) -> AgentNode:
        """Register an agent and attach to parent's children set.

        Raises:
            L0RegistryError: ALREADY_EXISTS, AGENT_NOT_FOUND, STATUS_TRANSITION_DENIED
        """
        async with self._lock:
            # Check duplicate
            if agent_id in self._agents:
                raise L0RegistryError(
                    L0ErrorCode.ALREADY_EXISTS,
                    f"Agent '{agent_id}' is already registered",
                )

            # Validate parent exists
            if parent_agent_id is not None and parent_agent_id not in self._agents:
                raise L0RegistryError(
                    L0ErrorCode.AGENT_NOT_FOUND,
                    f"Parent agent '{parent_agent_id}' not found",
                )

            # Depth limit check (v1 = 1): SUB must have PLAN parent
            if agent_type == AgentType.SUB and parent_agent_id is not None:
                parent = self._agents[parent_agent_id]
                if parent.agent_type != AgentType.PLAN:
                    raise L0RegistryError(
                        L0ErrorCode.STATUS_TRANSITION_DENIED,
                        f"Depth limit exceeded: SUB agent '{agent_id}' "
                        f"parent '{parent_agent_id}' is {parent.agent_type.value}, not PLAN",
                    )

            # Compute workspace path
            workspace_path = self._compute_workspace_path(
                agent_type, parent_agent_id, session_key, agent_id
            )

            # Create node
            node = AgentNode(
                agent_id=agent_id,
                parent_agent_id=parent_agent_id,
                session_key=session_key,
                agent_type=agent_type,
                status=AgentStatus.ACTIVE,
                workspace_path=workspace_path,
            )
            self._agents[agent_id] = node

            # Attach to parent
            if parent_agent_id is not None:
                self._agents[parent_agent_id].children.add(agent_id)

            # Maintain session roots
            sk_key = session_key.to_key()
            if agent_type == AgentType.MAIN:
                self._session_roots[sk_key] = agent_id

            logger.info(
                "Agent registered: %s type=%s parent=%s session=%s",
                agent_id,
                agent_type.value,
                parent_agent_id,
                sk_key,
            )

            self._mark_dirty()
            return node

    async def unregister_agent(self, agent_id: str) -> None:
        """Unregister agent and all descendants (cascade).

        Idempotent: nonexistent agent_id is a no-op.
        """
        async with self._lock:
            if agent_id not in self._agents:
                return

            node = self._agents[agent_id]
            sk_key = node.session_key.to_key()

            # Cascade: recursively unregister children first
            children = list(node.children)  # copy — will mutate during iteration
            for child_id in children:
                await self._unregister_cascade(child_id)

            # Remove from parent's children
            if node.parent_agent_id is not None:
                parent = self._agents.get(node.parent_agent_id)
                if parent is not None:
                    parent.children.discard(agent_id)

            # Remove from session roots if root
            if sk_key in self._session_roots and self._session_roots[sk_key] == agent_id:
                del self._session_roots[sk_key]

            del self._agents[agent_id]

            logger.info(
                "Agent unregistered: %s type=%s session=%s",
                agent_id,
                node.agent_type.value,
                sk_key,
            )
            self._mark_dirty()

    async def _unregister_cascade(self, agent_id: str) -> None:
        """Internal: recursive unregister without lock (caller holds lock)."""
        if agent_id not in self._agents:
            return
        node = self._agents[agent_id]

        # Recurse into children
        for child_id in list(node.children):
            await self._unregister_cascade(child_id)

        # Remove from parent
        if node.parent_agent_id is not None:
            parent = self._agents.get(node.parent_agent_id)
            if parent is not None:
                parent.children.discard(agent_id)

        del self._agents[agent_id]

    # ═══════════════════════════════════════════════════════════════
    # Status management
    # ═══════════════════════════════════════════════════════════════

    async def update_agent_status(self, agent_id: str, status: AgentStatus) -> None:
        """Update agent simplified status.

        Raises:
            L0RegistryError: AGENT_NOT_FOUND, STATUS_TRANSITION_DENIED
        """
        async with self._lock:
            node = self._agents.get(agent_id)
            if node is None:
                raise L0RegistryError(
                    L0ErrorCode.AGENT_NOT_FOUND,
                    f"Agent '{agent_id}' not found",
                )

            # Validate transition
            if node.status == AgentStatus.TERMINATED:
                raise L0RegistryError(
                    L0ErrorCode.STATUS_TRANSITION_DENIED,
                    f"Cannot transition TERMINATED agent '{agent_id}' to {status.value}",
                )

            old_status = node.status
            node.status = status

            # Remove from session roots if terminated
            if status == AgentStatus.TERMINATED:
                sk_key = node.session_key.to_key()
                if sk_key in self._session_roots:
                    del self._session_roots[sk_key]

            logger.info(
                "Agent status: %s %s → %s",
                agent_id,
                old_status.value,
                status.value,
            )
            self._mark_dirty()

    async def get_agent_status(self, agent_id: str) -> AgentStatus | None:
        """Get agent simplified status. Returns None if not found."""
        node = self._agents.get(agent_id)
        return node.status if node else None

    # ═══════════════════════════════════════════════════════════════
    # Queries
    # ═══════════════════════════════════════════════════════════════

    async def get_parent(self, agent_id: str) -> str | None:
        """Get direct parent agent_id. None for root."""
        node = self._agents.get(agent_id)
        return node.parent_agent_id if node else None

    async def get_session_key(self, agent_id: str) -> SessionKey | None:
        """Get agent's SessionKey."""
        node = self._agents.get(agent_id)
        return node.session_key if node else None

    async def get_root_plan_agent(self, agent_id: str) -> str | None:
        """Walk up the tree to find the first PLAN ancestor."""
        node = self._agents.get(agent_id)
        if node is None:
            return None

        # If self is PLAN, return self
        if node.agent_type == AgentType.PLAN:
            return agent_id

        # Walk up to find PLAN ancestor
        current = node
        while current.parent_agent_id is not None:
            parent = self._agents.get(current.parent_agent_id)
            if parent is None:
                break
            if parent.agent_type == AgentType.PLAN:
                return parent.agent_id
            current = parent

        return None  # No PLAN ancestor found (e.g., MainAgent)

    async def get_workspace_path(self, agent_id: str) -> PurePosixPath | None:
        """Get agent's pre-computed workspace path. None for MainAgent."""
        node = self._agents.get(agent_id)
        return node.workspace_path if node else None

    async def list_active_sessions(
        self, include_paused: bool = True
    ) -> list[SessionKey]:
        """List all active (and optionally paused) session keys.

        Args:
            include_paused: If True (default), include PAUSED sessions.
                            If False, only include sessions with ACTIVE agents.
        """
        active: set[str] = set()
        paused: set[str] = set()
        terminated_roots: set[str] = set()

        # Scan agents to determine per-session status
        for node in self._agents.values():
            sk_key = node.session_key.to_key()
            if node.status == AgentStatus.ACTIVE:
                active.add(sk_key)
            elif node.status == AgentStatus.PAUSED:
                paused.add(sk_key)
            elif node.status == AgentStatus.TERMINATED:
                terminated_roots.add(sk_key)

        # Include only sessions that have at least one ACTIVE (or PAUSED if allowed)
        result: list[SessionKey] = []
        seen: set[str] = set()
        for node in self._agents.values():
            sk_key = node.session_key.to_key()
            if sk_key in seen:
                continue
            seen.add(sk_key)

            if sk_key in active:
                result.append(node.session_key)
            elif include_paused and sk_key in paused:
                result.append(node.session_key)
            # TERMINATED sessions excluded

        return result

    async def get_session_agents(self, session_key: SessionKey) -> list[str]:
        """List all agent_ids belonging to a session."""
        sk_key = session_key.to_key()
        return [
            node.agent_id
            for node in self._agents.values()
            if node.session_key.to_key() == sk_key
        ]

    # ═══════════════════════════════════════════════════════════════
    # Relationship mutation
    # ═══════════════════════════════════════════════════════════════

    async def replace_parent(self, agent_id: str, new_parent_id: str) -> None:
        """Replace agent's parent (AMEND override scenario).

        Raises:
            L0RegistryError: AGENT_NOT_FOUND for either agent_id or new_parent_id.
        """
        async with self._lock:
            node = self._agents.get(agent_id)
            if node is None:
                raise L0RegistryError(
                    L0ErrorCode.AGENT_NOT_FOUND,
                    f"Agent '{agent_id}' not found",
                )
            if new_parent_id not in self._agents:
                raise L0RegistryError(
                    L0ErrorCode.AGENT_NOT_FOUND,
                    f"New parent '{new_parent_id}' not found",
                )

            old_parent_id = node.parent_agent_id

            # Remove from old parent
            if old_parent_id is not None:
                old_parent = self._agents.get(old_parent_id)
                if old_parent is not None:
                    old_parent.children.discard(agent_id)

            # Add to new parent
            node.parent_agent_id = new_parent_id
            self._agents[new_parent_id].children.add(agent_id)

            logger.info(
                "Agent parent replaced: %s %s → %s",
                agent_id,
                old_parent_id,
                new_parent_id,
            )
            self._mark_dirty()

    # ═══════════════════════════════════════════════════════════════
    # Persistence
    # ═══════════════════════════════════════════════════════════════

    async def save_snapshot(self) -> None:
        """Save current state to JSON snapshot (atomic via .tmp → rename).

        Called directly by tests, and via debounce after mutations.
        """
        async with self._lock:
            data = {
                "version": 1,
                "saved_at": time.time(),
                "workspace_root": str(self._workspace_root),
                "agents": [
                    node.to_dict() for node in self._agents.values()
                ],
                "session_roots": {
                    k: v for k, v in self._session_roots.items()
                },
            }

            # Ensure parent directory exists
            self._snapshot_path.parent.mkdir(parents=True, exist_ok=True)

            # Atomic write: .tmp → rename
            tmp_path = self._snapshot_path.with_suffix(".tmp")
            with open(tmp_path, "w") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            os.replace(tmp_path, self._snapshot_path)

            self._dirty = False
            logger.debug("Snapshot saved: %d agents", len(self._agents))

    async def load_snapshot(self) -> None:
        """Load state from JSON snapshot. No-op if file doesn't exist."""
        if not self._snapshot_path.exists():
            logger.info("No snapshot found at %s", self._snapshot_path)
            return

        async with self._lock:
            try:
                with open(self._snapshot_path) as f:
                    data = json.load(f)
            except (json.JSONDecodeError, OSError) as e:
                logger.warning("Failed to load snapshot: %s", e)
                return

            self._agents.clear()
            self._session_roots.clear()

            # Reconstruct SessionKey from saved key string
            # We need a reverse mapping: to_key() → SessionKey
            # For now, we reconstruct from the agent dict
            sk_cache: dict[str, SessionKey] = {}

            for agent_dict in data.get("agents", []):
                sk_key = agent_dict["session_key"]
                # Reconstruct SessionKey from encoded key
                # Since to_key() encodes 6 fields with ':', we need to decode
                # This is a simplified recovery — full from_key() is v2
                if sk_key not in sk_cache:
                    sk_cache[sk_key] = _session_key_from_key(sk_key)
                session_key = sk_cache[sk_key]

                node = AgentNode.from_dict(agent_dict, session_key)
                self._agents[node.agent_id] = node

                # Rebuild session roots
                if node.agent_type == AgentType.MAIN:
                    self._session_roots[sk_key] = node.agent_id

            logger.info(
                "Snapshot loaded: %d agents, %d sessions",
                len(self._agents),
                len(self._session_roots),
            )

    def _mark_dirty(self) -> None:
        """Mark state as dirty and schedule debounced save."""
        self._dirty = True
        if self._save_task is not None and not self._save_task.done():
            return
        self._save_task = asyncio.create_task(self._debounced_save())

    async def _debounced_save(self) -> None:
        """Wait 500ms for additional mutations, then save."""
        await asyncio.sleep(0.5)
        async with self._lock:
            if self._dirty:
                await self.save_snapshot()

    # ═══════════════════════════════════════════════════════════════
    # Internal helpers
    # ═══════════════════════════════════════════════════════════════

    def _compute_workspace_path(
        self,
        agent_type: AgentType,
        parent_agent_id: str | None,
        session_key: SessionKey,
        agent_id: str,
    ) -> PurePosixPath | None:
        """Compute workspace path based on agent type.

        - MAIN → None
        - PLAN → {root}/sessions/{session_key}/runtimes/plans/{agent_id}/
        - SUB  → inherit parent's workspace_path
        """
        if agent_type == AgentType.MAIN:
            return None

        if agent_type == AgentType.PLAN:
            sk_path = session_key.to_path()
            return (
                self._workspace_root
                / "sessions"
                / sk_path
                / "runtimes"
                / "plans"
                / agent_id
            )

        if agent_type == AgentType.SUB:
            if parent_agent_id is None:
                return None
            parent = self._agents.get(parent_agent_id)
            if parent is None:
                return None
            return parent.workspace_path

        return None


# ═══════════════════════════════════════════════════════════════════
# Snapshot recovery helper
# ═══════════════════════════════════════════════════════════════════


def _session_key_from_key(key: str) -> SessionKey:
    """Reconstruct SessionKey from to_key() output.

    to_key() encodes: URL-encode each field, join with ':', None→'_'.
    This function reverses that encoding.
    """
    import urllib.parse

    parts = key.split(":")
    if len(parts) != 6:
        raise ValueError(f"Expected 6 parts in session key, got {len(parts)}: {key}")

    def decode(s: str) -> str | None:
        if s == "_":
            return None
        return urllib.parse.unquote(s)

    adapter_name = urllib.parse.unquote(parts[0])
    room_id = urllib.parse.unquote(parts[1])
    sub_room = decode(parts[2])
    user_id = decode(parts[3])
    role_id = urllib.parse.unquote(parts[4])
    type_str = urllib.parse.unquote(parts[5])

    return SessionKey(
        adapter_name=adapter_name,
        room_id=room_id,
        sub_room=sub_room,
        user_id=user_id,
        role_id=role_id,
        type=type_str,  # type: ignore[arg-type]
    )
