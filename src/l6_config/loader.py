"""L6 Configuration Center — YAML + env var config loading for Sora Assistant.

Design: docs/design/概要设计/L6-配置中心.md
Detailed: docs/design/detailed/L6.detailed.md

v1 scope: Startup-only config injection, no hot-reload (P12).
"""

from __future__ import annotations

import os
import re
from pathlib import Path, PurePosixPath

import yaml


# ═══════════════════════════════════════════════════════════════════
# Exception
# ═══════════════════════════════════════════════════════════════════


class ConfigError(Exception):
    """Configuration loading or validation error."""


# ═══════════════════════════════════════════════════════════════════
# Env var substitution
# ═══════════════════════════════════════════════════════════════════

_ENV_PATTERN = re.compile(r"\$\{([^}]+)\}")


def _substitute_env(value: str) -> str:
    """Replace ${VAR_NAME} with os.environ['VAR_NAME'].

    Raises ConfigError if env var not set.
    """
    def _replacer(match: re.Match) -> str:
        var_name = match.group(1)
        val = os.environ.get(var_name)
        if val is None:
            raise ConfigError(
                f"Environment variable '{var_name}' is not set "
                f"(referenced in config value: {value!r})"
            )
        return val

    return _ENV_PATTERN.sub(_replacer, value)


def _substitute_env_in_dict(d: dict) -> dict:
    """Recursively substitute env vars in all string values of a dict."""
    result = {}
    for key, val in d.items():
        if isinstance(val, str):
            result[key] = _substitute_env(val)
        elif isinstance(val, dict):
            result[key] = _substitute_env_in_dict(val)
        elif isinstance(val, list):
            result[key] = [
                _substitute_env_in_dict(item) if isinstance(item, dict)
                else _substitute_env(item) if isinstance(item, str)
                else item
                for item in val
            ]
        else:
            result[key] = val
    return result


# ═══════════════════════════════════════════════════════════════════
# Config Loader
# ═══════════════════════════════════════════════════════════════════


class ConfigLoader:
    """Load and validate YAML configuration with env var substitution.

    Usage:
        loader = ConfigLoader(Path("config.yaml"))
        config = loader.load()
        errors = loader.validate(config)
        if errors:
            for e in errors:
                print(f"Config error: {e}", file=sys.stderr)
            sys.exit(1)
    """

    VALID_DANGER_LEVELS = {"denied", "none", "low", "medium", "high"}
    VALID_ADAPTERS = {"telegram", "discord"}

    def __init__(self, config_path: Path) -> None:
        self._config_path = config_path

    def load(self) -> "AppConfig":
        """Load YAML, substitute env vars, build AppConfig.

        Raises:
            ConfigError: File not found, YAML syntax error, missing env vars.
        """
        if not self._config_path.exists():
            raise ConfigError(f"Config file not found: {self._config_path}")

        with open(self._config_path) as f:
            try:
                raw = yaml.safe_load(f)
            except yaml.YAMLError as e:
                raise ConfigError(f"YAML syntax error in {self._config_path}: {e}")

        if raw is None:
            raw = {}

        # Substitute env vars throughout the dict
        raw = _substitute_env_in_dict(raw)

        return self._build_config(raw)

    def validate(self, config: "AppConfig") -> list[str]:
        """Validate config, returning list of error messages (empty = valid)."""
        errors: list[str] = []

        # Adapters
        for name in config.adapters.enabled:
            if name not in self.VALID_ADAPTERS:
                errors.append(f"Unknown adapter '{name}' — must be one of {self.VALID_ADAPTERS}")

        for platform in ["telegram", "discord"]:
            adapter = getattr(config.adapters, platform, None)
            if adapter is None:
                continue
            for i, bot in enumerate(adapter.bots):
                if not bot.role_id:
                    errors.append(f"adapters.{platform}.bots[{i}].role_id is required")

        # Danger levels
        dl = config.executor.danger_levels
        if dl and dl.mcp and dl.mcp.default not in self.VALID_DANGER_LEVELS:
            errors.append(f"executor.danger_levels.mcp.default='{dl.mcp.default}' invalid")
        if dl and dl.shell and dl.shell.default not in self.VALID_DANGER_LEVELS:
            errors.append(f"executor.danger_levels.shell.default='{dl.shell.default}' invalid")
        if dl and dl.python and dl.python.default not in self.VALID_DANGER_LEVELS:
            errors.append(f"executor.danger_levels.python.default='{dl.python.default}' invalid")

        # Task regret defaults keys
        valid_task_types = {t.value for t in _get_task_type_enum()}
        valid_task_types.add("default")
        for key in config.task_regret_defaults.__dict__:
            if key.startswith("_"):
                continue
            if key not in valid_task_types:
                errors.append(
                    f"task_regret_defaults key '{key}' does not match any TaskType enum value"
                )

        # Concurrency
        if config.concurrency.max_concurrent_plans < 1:
            errors.append("concurrency.max_concurrent_plans must be >= 1")

        return errors

    # ── Internal builders ──

    def _build_config(self, raw: dict) -> "AppConfig":
        from .models import (
            AppConfig,
            AdaptersConfig,
            PlatformAdapterConfig,
            BotConfig,
            SessionConfig,
            ConcurrencyConfig,
            LLMConfig,
            PendingConfirmsConfig,
            RulesConfig,
            ExecutorConfig,
            DangerLevelsConfig,
            BackendDangerConfig,
            ShellToolConfig,
            SandboxConfig,
            DockerSandboxConfig,
            PythonExecutorConfig,
            DreamingConfig,
            Stage2Config,
            TriggerConfig,
            ArchiveConfig,
            EmbeddingConfig,
            SearchConfig,
            HybridSearchConfig,
            SchedulerConfig,
            ScheduleDef,
            SkillsConfig,
            TaskRegretDefaultsConfig,
            DefaultsConfig,
            SharingConfig,
            IdentityConfig,
            AccessRule,
            AccessMember,
        )

        # ── adapters ──
        adapters_raw = raw.get("adapters", {})
        adapters = AdaptersConfig(
            enabled=adapters_raw.get("enabled", []),
            telegram=self._build_platform_adapter(adapters_raw.get("telegram", {})),
            discord=self._build_platform_adapter(adapters_raw.get("discord", {})),
        )

        # ── session ──
        session_raw = raw.get("session", {})
        session = SessionConfig(
            mode=session_raw.get("mode", "shared"),
        )

        # ── concurrency ──
        conc_raw = raw.get("concurrency", {})
        concurrency = ConcurrencyConfig(
            mode=conc_raw.get("mode", "parallel"),
            max_concurrent_plans=conc_raw.get("max_concurrent_plans", 3),
            plan_timeout_seconds=conc_raw.get("plan_timeout_seconds", 300),
            plan_interrupt_grace_seconds=conc_raw.get("plan_interrupt_grace_seconds", 30),
            scheduled_task_priority=conc_raw.get("scheduled_task_priority", "low"),
        )

        # ── llm ──
        llm_raw = raw.get("llm", {})
        llm = LLMConfig(provider=llm_raw.get("provider", "openai"))

        # ── pending_confirms ──
        pc_raw = raw.get("pending_confirms", {})
        pending_confirms = PendingConfirmsConfig(
            window_size=pc_raw.get("window_size", 3),
            max_attempts=pc_raw.get("max_attempts", 3),
        )

        # ── rules ──
        rules_raw = raw.get("rules", {})
        rules = RulesConfig(
            cancel_keywords=rules_raw.get("cancel_keywords", []),
            confirm_patterns=rules_raw.get("confirm_patterns", []),
        )

        # ── executor ──
        exec_raw = raw.get("executor", {})
        dl_raw = exec_raw.get("danger_levels", {})
        danger_levels = DangerLevelsConfig(
            mcp=self._build_backend_danger(dl_raw.get("mcp", {})),
            shell=self._build_backend_danger(dl_raw.get("shell", {})),
            python=self._build_backend_danger(dl_raw.get("python", {})),
        )

        sb_raw = exec_raw.get("sandbox", {})
        docker_raw = sb_raw.get("docker", {})
        sandbox = SandboxConfig(
            shell_timeout=sb_raw.get("shell_timeout", 30),
            python_timeout=sb_raw.get("python_timeout", 60),
            max_output_size=sb_raw.get("max_output_size", 1048576),
            docker=DockerSandboxConfig(
                image=docker_raw.get("image", "sora-sandbox:latest"),
                network_mode=docker_raw.get("network_mode", "none"),
                cpu_limit=docker_raw.get("cpu_limit", "1.0"),
                memory_limit=docker_raw.get("memory_limit", "512m"),
                readonly_rootfs=docker_raw.get("readonly_rootfs", True),
            ),
        )

        executor = ExecutorConfig(
            danger_levels=danger_levels,
            sandbox=sandbox,
            python=PythonExecutorConfig(default=dl_raw.get("python", {}).get("default", "high")),
        )

        # ── dreaming ──
        dream_raw = raw.get("dreaming", {})
        dreaming = DreamingConfig(
            stage2=Stage2Config(
                enabled=dream_raw.get("stage2", {}).get("enabled", True),
                daily_token_budget=dream_raw.get("stage2", {}).get("daily_token_budget", 10000),
                llm_model=dream_raw.get("stage2", {}).get("llm_model", "deepseek-v3-lite"),
                max_concurrent_stage2=dream_raw.get("stage2", {}).get("max_concurrent_stage2", 3),
            ),
            trigger=TriggerConfig(
                cron_schedule=dream_raw.get("trigger", {}).get("cron_schedule", "0 3 * * *"),
                idle_threshold_minutes=dream_raw.get("trigger", {}).get("idle_threshold_minutes", 30),
                memory_pressure_threshold=dream_raw.get("trigger", {}).get("memory_pressure_threshold", 20),
            ),
            archive=ArchiveConfig(
                ttl_days=dream_raw.get("archive", {}).get("ttl_days", 365),
            ),
        )

        # ── embedding ──
        emb_raw = raw.get("embedding", {})
        embedding = EmbeddingConfig(
            model=emb_raw.get("model", "shibing624/text2vec-base-chinese"),
            dim=emb_raw.get("dim", 384),
            batch_size=emb_raw.get("batch_size", 32),
        )

        # ── search ──
        search_raw = raw.get("search", {})
        hybrid_raw = search_raw.get("hybrid", {})
        search = SearchConfig(
            hybrid=HybridSearchConfig(
                vector_weight=hybrid_raw.get("vector_weight", 0.7),
                rrf_k=hybrid_raw.get("rrf_k", 60),
                candidate_pool_size=hybrid_raw.get("candidate_pool_size", 50),
            ),
        )

        # ── scheduler ──
        sched_raw = raw.get("scheduler", {})
        schedules = [
            ScheduleDef(
                id=s.get("id", ""),
                cron=s.get("cron", ""),
                intent=s.get("intent", ""),
                target=s.get("target", "*"),
                bypass_orchestration=s.get("bypass_orchestration", False),
                priority=s.get("priority", "low"),
            )
            for s in sched_raw.get("schedules", [])
        ]
        scheduler = SchedulerConfig(
            enabled=sched_raw.get("enabled", True),
            max_fan_out=sched_raw.get("max_fan_out", 100),
            schedules=schedules,
        )

        # ── skills ──
        skills_raw = raw.get("skills", {})
        skills = SkillsConfig(
            enabled=skills_raw.get("enabled", True),
            scan_paths=skills_raw.get("scan_paths", []),
            auto_reload=skills_raw.get("auto_reload", False),
            naming_conflict=skills_raw.get("naming_conflict", "error"),
        )

        # ── task_regret_defaults ──
        trd_raw = raw.get("task_regret_defaults", {})
        task_regret_defaults = TaskRegretDefaultsConfig(
            search=trd_raw.get("search", "none"),
            code_generation=trd_raw.get("code_generation", "low"),
            file_operation=trd_raw.get("file_operation", "medium"),
            external_api=trd_raw.get("external_api", "high"),
            payment=trd_raw.get("payment", "high"),
            shell_free_mode=trd_raw.get("shell_free_mode", "high"),
            python_free_mode=trd_raw.get("python_free_mode", "high"),
        )

        # ── defaults ──
        def_raw = raw.get("defaults", {})
        defaults = DefaultsConfig(
            user_quick_cancel_mode=def_raw.get("user_quick_cancel_mode", False),
        )

        # ── sharing ──
        sharing_raw = raw.get("sharing", {})
        identities = {
            name: IdentityConfig(
                platform_ids=idata.get("platform_ids", []),
                display_name=idata.get("display_name", name),
            )
            for name, idata in sharing_raw.get("identities", {}).items()
        }
        access_rules = [
            AccessRule(
                resource=ar.get("resource", ""),
                description=ar.get("description", ""),
                path=ar.get("path", ""),
                conflict_strategy=ar.get("conflict_strategy", "optimistic"),
                members=[
                    AccessMember(
                        identity=m.get("identity", ""),
                        from_=m.get("from", "*"),
                        access=m.get("access", "read_only"),
                    )
                    for m in ar.get("members", [])
                ],
            )
            for ar in sharing_raw.get("access_rules", [])
        ]
        sharing = SharingConfig(identities=identities, access_rules=access_rules)

        return AppConfig(
            adapters=adapters,
            session=session,
            concurrency=concurrency,
            llm=llm,
            pending_confirms=pending_confirms,
            rules=rules,
            executor=executor,
            dreaming=dreaming,
            embedding=embedding,
            search=search,
            scheduler=scheduler,
            skills=skills,
            task_regret_defaults=task_regret_defaults,
            defaults=defaults,
            sharing=sharing,
            workspace_root=PurePosixPath(raw.get("workspace_root", "/tmp/sora_workspace")),
        )

    def _build_platform_adapter(self, raw: dict) -> "PlatformAdapterConfig":
        from .models import PlatformAdapterConfig, BotConfig

        bots = [
            BotConfig(
                token=b.get("token", ""),
                role_id=b.get("role_id", ""),
                webhook_url=b.get("webhook_url"),
            )
            for b in raw.get("bots", [])
        ]
        return PlatformAdapterConfig(bots=bots)

    def _build_backend_danger(self, raw: dict) -> "BackendDangerConfig":
        from .models import BackendDangerConfig, ShellToolConfig

        tools = [
            ShellToolConfig(
                command=t.get("command", ""),
                description=t.get("description", ""),
                args_schema=t.get("args_schema", {}),
                danger_level=t.get("danger_level", "medium"),
                skip_confirm=t.get("skip_confirm", False),
            )
            for t in raw.get("tools", [])
        ]
        return BackendDangerConfig(
            default=raw.get("default", "medium"),
            overrides=raw.get("overrides", {}),
            tools=tools,
        )


def _get_task_type_enum():
    """Lazy import to avoid circular dependency during module load."""
    from src.common.enums import TaskType

    return TaskType
