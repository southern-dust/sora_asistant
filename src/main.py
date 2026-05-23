"""Sora Assistant — Unified Bootstrap Entry Point.

Wires all 7 layers together:
  L6: Load configuration
  L0: Initialize registry
  L4: Initialize memory service
  L3: Initialize execution engine
  L2: Per-session MainAgent factory
  L1: Start adapters
  L5: Start scheduler

Usage:
  python -m src.main                     # Load config.yaml from project root
  python -m src.main --config path.yaml  # Custom config path
  python -m src.main --demo              # Interactive demo mode
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import signal
import sys
from pathlib import Path, PurePosixPath

from src.common.session_key import SessionKey
from src.common.enums import AgentType

from src.l0_base.registry import L0Registry
from src.l6_config.loader import ConfigLoader, ConfigError
from src.l4_memory.service import MemoryService
from src.l3_executor.engine import ExecutionEngine
from src.l2_orchestrator.main_agent import MainAgent
from src.l1_gateway.adapter import TelegramAdapter, DiscordAdapter
from src.l5_scheduler.manager import SchedulerManager, ScheduleDef

logger = logging.getLogger("sora")


# ═══════════════════════════════════════════════════════════════════
# App Context — holds all layer instances
# ═══════════════════════════════════════════════════════════════════


class AppContext:
    """Singleton holding all initialized layer instances."""

    def __init__(self) -> None:
        self.config = None  # AppConfig
        self.l0: L0Registry | None = None
        self.l4: MemoryService | None = None
        self.l3: ExecutionEngine | None = None
        self.adapters: dict[str, "TelegramAdapter | DiscordAdapter"] = {}
        self.scheduler: SchedulerManager | None = None
        # Per-session MainAgent instances — keyed by SessionKey.to_key()
        self.sessions: dict[str, MainAgent] = {}


_app: AppContext | None = None


def get_app() -> AppContext:
    """Get the global app context. Raises if not initialized."""
    if _app is None:
        raise RuntimeError("App not initialized. Call init_app() first.")
    return _app


# ═══════════════════════════════════════════════════════════════════
# Bootstrap
# ═══════════════════════════════════════════════════════════════════


async def init_app(config_path: Path) -> AppContext:
    """Initialize all 7 layers in dependency order.

    Order:
      1. L6 Config → load and validate
      2. L0 Registry → workspace_root from config
      3. L4 Memory → in-memory service
      4. L3 Executor → register with L0 + L4
      5. L1 Adapters → start Telegram/Discord stubs
      6. L5 Scheduler → register schedules from config
      7. L2 sessions → created lazily on first message
    """
    global _app
    ctx = AppContext()

    logger.info("╔══════════════════════════════════════════════╗")
    logger.info("║   Sora Assistant v1 MVP — Starting Up       ║")
    logger.info("╚══════════════════════════════════════════════╝")

    # ── 1. L6: Load configuration ──
    logger.info("[L6] Loading configuration from %s", config_path)
    loader = ConfigLoader(config_path)
    config = loader.load()
    errors = loader.validate(config)
    if errors:
        for err in errors:
            logger.error("[L6] Config error: %s", err)
        raise ConfigError(f"Invalid configuration: {len(errors)} error(s)")

    ctx.config = config
    ws_root = PurePosixPath(os.path.expanduser(str(config.workspace_root)))
    logger.info("[L6] ✓ Config loaded: mode=%s, max_plans=%d, workspace=%s",
                config.session.mode, config.concurrency.max_concurrent_plans, ws_root)

    # ── 2. L0: Initialize registry ──
    logger.info("[L0] Initializing registry")
    ctx.l0 = L0Registry(workspace_root=ws_root)
    logger.info("[L0] ✓ Registry ready")

    # ── 3. L4: Initialize memory service ──
    logger.info("[L4] Initializing memory service")
    ctx.l4 = MemoryService()
    logger.info("[L4] ✓ Memory service ready (in-memory, M0 cap=%d)", 20)

    # ── 4. L3: Initialize execution engine ──
    logger.info("[L3] Initializing execution engine")
    ctx.l3 = ExecutionEngine(
        l0_registry=ctx.l0,
        workspace_root=ws_root,
    )
    caps = await ctx.l3.get_capabilities()
    logger.info("[L3] ✓ Execution engine ready: %d tools registered", len(caps.list_all()))

    # ── 5. L1: Start adapters ──
    logger.info("[L1] Initializing adapters: %s", config.adapters.enabled)
    if "telegram" in config.adapters.enabled and config.adapters.telegram.bots:
        bot = config.adapters.telegram.bots[0]
        ctx.adapters["telegram"] = TelegramAdapter(
            role_id=bot.role_id, token=bot.token
        )
        logger.info("[L1] ✓ Telegram adapter ready (role=%s)", bot.role_id)
    if "discord" in config.adapters.enabled and config.adapters.discord.bots:
        bot = config.adapters.discord.bots[0]
        ctx.adapters["discord"] = DiscordAdapter(
            role_id=bot.role_id, token=bot.token
        )
        logger.info("[L1] ✓ Discord adapter ready (role=%s)", bot.role_id)

    # ── 6. L5: Start scheduler ──
    logger.info("[L5] Initializing scheduler")
    ctx.scheduler = SchedulerManager(
        max_fan_out=config.scheduler.max_fan_out,
        enabled=config.scheduler.enabled,
    )
    for sched in config.scheduler.schedules:
        ctx.scheduler.add_schedule(
            ScheduleDef(
                id=sched.id,
                cron=sched.cron,
                intent=sched.intent,
                target=sched.target,
                bypass_orchestration=sched.bypass_orchestration,
                priority=sched.priority,
            )
        )
    logger.info("[L5] ✓ Scheduler ready: %d schedules registered",
                len(ctx.scheduler.list_schedules()))

    logger.info("═" * 46)
    logger.info("  Sora Assistant v1 MVP — Ready")
    logger.info("  Layers:  L0 ✓  L1 ✓  L2 ⟳  L3 ✓  L4 ✓  L5 ✓  L6 ✓")
    logger.info("═" * 46)

    _app = ctx
    return ctx


# ═══════════════════════════════════════════════════════════════════
# Session management (L2 lazy loading)
# ═══════════════════════════════════════════════════════════════════


def get_or_create_session(ctx: AppContext, session_key: SessionKey) -> MainAgent:
    """Get existing MainAgent or create a new one (lazy loading)."""
    key = session_key.to_key()
    if key not in ctx.sessions:
        logger.info("[L2] Creating MainAgent for session %s", key)
        ctx.sessions[key] = MainAgent(session_key)
    return ctx.sessions[key]


async def process_user_message(
    ctx: AppContext,
    adapter_name: str,
    room_id: str,
    user_id: str | None,
    text: str,
    session_type: str = "direct",
    sub_room: str | None = None,
) -> dict:
    """Full pipeline: receive message → L1 normalize → L2 process → reply.

    This is the end-to-end message processing flow.
    """
    # L1: Build session key
    adapter = ctx.adapters.get(adapter_name)
    if adapter is None:
        return {"error": f"No adapter for '{adapter_name}'"}

    from src.common.models import StandardMessage
    msg = StandardMessage(
        adapter_name=adapter_name,
        message_id=f"{adapter_name}_{int(asyncio.get_event_loop().time())}",
        timestamp=asyncio.get_event_loop().time(),
        trace_id=f"trace_{adapter_name}_{room_id}",
        user_id=user_id or "unknown",
        room_id=room_id,
        sub_room=sub_room,
        text=text,
    )

    session_key = adapter.build_session_key(msg, session_type)
    agent = get_or_create_session(ctx, session_key)

    # L2: Process through IA
    output = await agent.process_message(msg)

    return {
        "session_key": session_key.to_key(),
        "reply": output.reply,
        "relations": [r.type.value for r in output.relationships],
        "state": agent.session_state.value,
        "active_tasks": len(agent.active_tasks),
        "paused_tasks": len(agent.paused_tasks),
    }


# ═══════════════════════════════════════════════════════════════════
# Demo mode
# ═══════════════════════════════════════════════════════════════════


async def demo_mode(ctx: AppContext) -> None:
    """Interactive demo: simulate a conversation with L2 via command line."""
    print("\n  🧪 Demo Mode — type messages, Ctrl+C to exit\n")

    adapter_name = "telegram"
    room_id = "demo_room"
    user_id = "demo_user"

    while True:
        try:
            text = input("  You: ").strip()
            if not text:
                continue
            if text.lower() in ("quit", "exit", "q"):
                break

            result = await process_user_message(
                ctx, adapter_name, room_id, user_id, text
            )
            for reply_text in result["reply"].values():
                print(f"  Sora: {reply_text}")
            if result["relations"]:
                print(f"  [{', '.join(result['relations'])} | "
                      f"state={result['state']} | "
                      f"active={result['active_tasks']} | "
                      f"paused={result['paused_tasks']}]")

        except (KeyboardInterrupt, EOFError):
            break

    print("\n  Demo ended.")


# ═══════════════════════════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════════════════════════


def main() -> None:
    parser = argparse.ArgumentParser(description="Sora Assistant v1 MVP")
    parser.add_argument(
        "--config", "-c",
        type=Path,
        default=Path("config.yaml"),
        help="Path to config YAML file (default: config.yaml)",
    )
    parser.add_argument(
        "--demo", "-d",
        action="store_true",
        help="Run interactive demo mode",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Enable DEBUG logging",
    )
    args = parser.parse_args()

    # Logging
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    async def run() -> None:
        try:
            ctx = await init_app(args.config)

            if args.demo:
                await demo_mode(ctx)
            else:
                logger.info("Sora Assistant running. Use --demo for interactive mode.")
                # Keep alive
                stop_event = asyncio.Event()
                for sig in (signal.SIGINT, signal.SIGTERM):
                    asyncio.get_event_loop().add_signal_handler(
                        sig, lambda: stop_event.set()
                    )
                await stop_event.wait()

        except ConfigError as e:
            logger.critical("Configuration error: %s", e)
            sys.exit(1)
        except Exception as e:
            logger.critical("Fatal error: %s", e, exc_info=args.verbose)
            sys.exit(1)

    asyncio.run(run())


if __name__ == "__main__":
    main()
