"""Tests for L6 Configuration Center — YAML loading, env var substitution, validation.

Based on: docs/design/概要设计/L6-配置中心.md
Detailed design: docs/design/detailed/L6.detailed.md
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path, PurePosixPath

import pytest

from src.common.enums import TaskType


# ═══════════════════════════════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════════════════════════════


def _write_yaml(content: str) -> Path:
    """Write YAML content to a temporary file, return path."""
    fd, path = tempfile.mkstemp(suffix=".yaml")
    with os.fdopen(fd, "w") as f:
        f.write(content)
    return Path(path)


MINIMAL_YAML = """
adapters:
  enabled: ["telegram"]
  telegram:
    bots:
      - token: "test_token"
        role_id: "work_assistant"
workspace_root: "/tmp/test_ws"
"""


# ═══════════════════════════════════════════════════════════════════
# Basic loading
# ═══════════════════════════════════════════════════════════════════


class TestBasicLoading:
    """ConfigLoader.load() — YAML parsing and object construction."""

    def test_load_minimal_config(self):
        from src.l6_config.loader import ConfigLoader

        path = _write_yaml(MINIMAL_YAML)
        try:
            loader = ConfigLoader(path)
            config = loader.load()
            assert config.adapters.enabled == ["telegram"]
            assert config.workspace_root == PurePosixPath("/tmp/test_ws")
        finally:
            path.unlink(missing_ok=True)

    def test_load_full_config(self):
        from src.l6_config.loader import ConfigLoader

        full_yaml = """
adapters:
  enabled: ["telegram", "discord"]
  telegram:
    bots:
      - token: "tg_token_1"
        role_id: "work_assistant"
        webhook_url: "https://example.com/webhook"
      - token: "tg_token_2"
        role_id: "personal_assistant"
  discord:
    bots:
      - token: "dc_token"
        role_id: "work_assistant"
session:
  mode: "shared"
concurrency:
  mode: "parallel"
  max_concurrent_plans: 3
  plan_timeout_seconds: 300
  plan_interrupt_grace_seconds: 30
  scheduled_task_priority: "low"
llm:
  provider: "openai"
pending_confirms:
  window_size: 3
  max_attempts: 3
rules:
  cancel_keywords: ["算了", "不去了"]
  confirm_patterns: ["确认", "是的"]
executor:
  danger_levels:
    mcp:
      default: "medium"
      overrides:
        "filesystem.read_file": "low"
    shell:
      default: "high"
      tools:
        - command: "ls"
          description: "List directory"
          danger_level: "none"
          skip_confirm: true
    python:
      default: "high"
  sandbox:
    shell_timeout: 30
    python_timeout: 60
    max_output_size: 1048576
    docker:
      image: "sora-sandbox:latest"
      network_mode: "none"
      cpu_limit: "1.0"
      memory_limit: "512m"
      readonly_rootfs: true
dreaming:
  stage2:
    enabled: true
    daily_token_budget: 10000
    llm_model: "deepseek-v3-lite"
    max_concurrent_stage2: 3
  trigger:
    cron_schedule: "0 3 * * *"
    idle_threshold_minutes: 30
    memory_pressure_threshold: 20
  archive:
    ttl_days: 365
embedding:
  model: "shibing624/text2vec-base-chinese"
  dim: 384
  batch_size: 32
search:
  hybrid:
    vector_weight: 0.7
    rrf_k: 60
    candidate_pool_size: 50
scheduler:
  enabled: true
  max_fan_out: 100
  schedules:
    - id: "morning_greeting"
      cron: "0 8 * * *"
      intent: "早安播报"
      target: "*"
      bypass_orchestration: false
      priority: "low"
skills:
  enabled: true
  scan_paths: ["./skills/builtin/"]
  auto_reload: false
  naming_conflict: "error"
task_regret_defaults:
  search: none
  code_generation: low
  file_operation: medium
  external_api: high
  payment: high
defaults:
  user_quick_cancel_mode: false
workspace_root: "/tmp/ws"
sharing:
  identities:
    alice:
      platform_ids: ["tg:123456"]
      display_name: "Alice"
  access_rules:
    - resource: "workspace:team_project"
      description: "Team project workspace"
      path: "/workspace/shared/team_project"
      conflict_strategy: "optimistic"
      members:
        - identity: "alice"
          from: "dc:guild_111/channel_dev"
          access: "read_write"
"""
        path = _write_yaml(full_yaml)
        try:
            loader = ConfigLoader(path)
            config = loader.load()

            # Verify key sections
            assert config.adapters.enabled == ["telegram", "discord"]
            assert len(config.adapters.telegram.bots) == 2
            assert config.adapters.telegram.bots[0].role_id == "work_assistant"
            assert config.session.mode == "shared"
            assert config.concurrency.max_concurrent_plans == 3
            assert config.llm.provider == "openai"
            assert config.rules.cancel_keywords == ["算了", "不去了"]
            assert config.executor.sandbox.docker.image == "sora-sandbox:latest"
            assert config.executor.sandbox.docker.readonly_rootfs is True
            assert config.dreaming.stage2.enabled is True
            assert config.embedding.dim == 384
            assert config.scheduler.enabled is True
            assert len(config.scheduler.schedules) == 1
            assert config.scheduler.schedules[0].id == "morning_greeting"
            assert config.skills.naming_conflict == "error"
            assert config.task_regret_defaults.search == "none"
            assert config.task_regret_defaults.payment == "high"
            assert config.defaults.user_quick_cancel_mode is False
            assert config.sharing.identities["alice"].display_name == "Alice"
            assert len(config.sharing.access_rules) == 1
            assert config.workspace_root == PurePosixPath("/tmp/ws")
        finally:
            path.unlink(missing_ok=True)

    def test_default_values(self):
        """Unspecified fields get sensible defaults."""
        from src.l6_config.loader import ConfigLoader

        path = _write_yaml(MINIMAL_YAML)
        try:
            loader = ConfigLoader(path)
            config = loader.load()
            # Concurrency defaults
            assert config.concurrency.max_concurrent_plans == 3
            assert config.concurrency.plan_timeout_seconds == 300
            # Session defaults
            assert config.session.mode == "shared"
            # Pending confirms defaults
            assert config.pending_confirms.window_size == 3
            assert config.pending_confirms.max_attempts == 3
            # Skills defaults
            assert config.skills.auto_reload is False
            # Defaults
            assert config.defaults.user_quick_cancel_mode is False
        finally:
            path.unlink(missing_ok=True)


# ═══════════════════════════════════════════════════════════════════
# Environment variable substitution
# ═══════════════════════════════════════════════════════════════════


class TestEnvSubstitution:
    """ConfigLoader.load() — ${VAR_NAME} → os.environ lookup."""

    def test_env_var_substitution(self):
        from src.l6_config.loader import ConfigLoader

        os.environ["TEST_L6_TOKEN"] = "my_secret_token"
        os.environ["TEST_L6_ROLE"] = "custom_role"

        yaml = """
adapters:
  enabled: ["telegram"]
  telegram:
    bots:
      - token: "${TEST_L6_TOKEN}"
        role_id: "${TEST_L6_ROLE}"
workspace_root: "/tmp/ws"
"""
        path = _write_yaml(yaml)
        try:
            loader = ConfigLoader(path)
            config = loader.load()
            assert config.adapters.telegram.bots[0].token == "my_secret_token"
            assert config.adapters.telegram.bots[0].role_id == "custom_role"
        finally:
            path.unlink(missing_ok=True)
            del os.environ["TEST_L6_TOKEN"]
            del os.environ["TEST_L6_ROLE"]

    def test_missing_env_var_raises(self):
        from src.l6_config.loader import ConfigLoader, ConfigError

        yaml = """
adapters:
  enabled: ["telegram"]
  telegram:
    bots:
      - token: "${MISSING_VAR_THAT_DOES_NOT_EXIST}"
        role_id: "work"
workspace_root: "/tmp/ws"
"""
        path = _write_yaml(yaml)
        try:
            loader = ConfigLoader(path)
            with pytest.raises(ConfigError, match="MISSING_VAR_THAT_DOES_NOT_EXIST"):
                loader.load()
        finally:
            path.unlink(missing_ok=True)


# ═══════════════════════════════════════════════════════════════════
# Validation
# ═══════════════════════════════════════════════════════════════════


class TestValidation:
    """ConfigLoader.validate() — schema enforcement."""

    def test_invalid_adapter_name(self):
        from src.l6_config.loader import ConfigLoader

        yaml = """
adapters:
  enabled: ["wechat"]
  telegram:
    bots: []
workspace_root: "/tmp/ws"
"""
        path = _write_yaml(yaml)
        try:
            loader = ConfigLoader(path)
            errors = loader.validate(loader.load())
            assert len(errors) > 0
            assert any("wechat" in e for e in errors)
        finally:
            path.unlink(missing_ok=True)

    def test_missing_role_id(self):
        from src.l6_config.loader import ConfigLoader

        yaml = """
adapters:
  enabled: ["telegram"]
  telegram:
    bots:
      - token: "test"
workspace_root: "/tmp/ws"
"""
        path = _write_yaml(yaml)
        try:
            loader = ConfigLoader(path)
            config = loader.load()
            errors = loader.validate(config)
            assert len(errors) > 0
            assert any("role_id" in e.lower() for e in errors)
        finally:
            path.unlink(missing_ok=True)

    def test_invalid_danger_level(self):
        from src.l6_config.loader import ConfigLoader

        yaml = """
adapters:
  enabled: ["telegram"]
  telegram:
    bots:
      - token: "test"
        role_id: "work"
executor:
  danger_levels:
    mcp:
      default: "extreme"
    shell:
      default: "high"
    python:
      default: "high"
workspace_root: "/tmp/ws"
"""
        path = _write_yaml(yaml)
        try:
            loader = ConfigLoader(path)
            config = loader.load()
            errors = loader.validate(config)
            assert len(errors) > 0
            assert any("extreme" in e for e in errors)
        finally:
            path.unlink(missing_ok=True)

    def test_valid_config_no_errors(self):
        from src.l6_config.loader import ConfigLoader

        path = _write_yaml(MINIMAL_YAML)
        try:
            loader = ConfigLoader(path)
            config = loader.load()
            errors = loader.validate(config)
            assert errors == []
        finally:
            path.unlink(missing_ok=True)

    def test_task_regret_defaults_keys_match_tasktype(self):
        """All keys in task_regret_defaults must be valid TaskType values.

        Unknown YAML keys are silently ignored (dataclass behavior).
        Known keys with valid TaskType enum values pass validation.
        """
        from src.l6_config.loader import ConfigLoader

        # Valid keys from TaskType enum
        yaml = MINIMAL_YAML + """
task_regret_defaults:
  search: none
  code_generation: low
"""
        path = _write_yaml(yaml)
        try:
            loader = ConfigLoader(path)
            config = loader.load()
            assert config.task_regret_defaults.search == "none"
            assert config.task_regret_defaults.code_generation == "low"
            errors = loader.validate(config)
            assert errors == []
        finally:
            path.unlink(missing_ok=True)


# ═══════════════════════════════════════════════════════════════════
# Error handling
# ═══════════════════════════════════════════════════════════════════


class TestErrorHandling:
    """ConfigLoader error cases."""

    def test_file_not_found(self):
        from src.l6_config.loader import ConfigLoader, ConfigError

        loader = ConfigLoader(Path("/nonexistent/config.yaml"))
        with pytest.raises(ConfigError, match="not found"):
            loader.load()

    def test_invalid_yaml_syntax(self):
        from src.l6_config.loader import ConfigLoader, ConfigError

        yaml_content = """
adapters:
  enabled: ["telegram"
    - broken: indentation
"""
        path = _write_yaml(yaml_content)
        try:
            loader = ConfigLoader(path)
            with pytest.raises(ConfigError):
                loader.load()
        finally:
            path.unlink(missing_ok=True)


# ═══════════════════════════════════════════════════════════════════
# Config model tests
# ═══════════════════════════════════════════════════════════════════


class TestConfigModels:
    """Direct instantiation of config dataclasses."""

    def test_bot_config_construction(self):
        from src.l6_config.models import BotConfig

        bot = BotConfig(token="abc", role_id="work_assistant", webhook_url="http://example.com")
        assert bot.token == "abc"
        assert bot.role_id == "work_assistant"

    def test_danger_levels_config(self):
        from src.l6_config.models import DangerLevelsConfig, BackendDangerConfig, ShellToolConfig

        dl = DangerLevelsConfig(
            mcp=BackendDangerConfig(default="medium", overrides={"filesystem.read_file": "low"}),
            shell=BackendDangerConfig(
                default="high",
                tools=[ShellToolConfig(command="ls", description="List", danger_level="none")],
            ),
            python=BackendDangerConfig(default="high"),
        )
        assert dl.mcp.default == "medium"
        assert dl.shell.tools[0].command == "ls"

    def test_sandbox_config(self):
        from src.l6_config.models import SandboxConfig, DockerSandboxConfig

        docker = DockerSandboxConfig(
            image="sora-sandbox:latest",
            network_mode="none",
            cpu_limit="1.0",
            memory_limit="512m",
            readonly_rootfs=True,
        )
        sb = SandboxConfig(
            shell_timeout=30,
            python_timeout=60,
            max_output_size=1048576,
            docker=docker,
        )
        assert sb.docker.readonly_rootfs is True
        assert sb.shell_timeout == 30

    def test_sharing_config(self):
        from src.l6_config.models import (
            SharingConfig,
            IdentityConfig,
            AccessRule,
            AccessMember,
        )

        sharing = SharingConfig(
            identities={
                "alice": IdentityConfig(
                    platform_ids=["tg:123456"],
                    display_name="Alice",
                ),
            },
            access_rules=[
                AccessRule(
                    resource="workspace:team_project",
                    description="Team project",
                    path="/workspace/shared/team_project",
                    conflict_strategy="optimistic",
                    members=[
                        AccessMember(identity="alice", from_="*", access="read_write"),
                    ],
                ),
            ],
        )
        assert sharing.identities["alice"].display_name == "Alice"
        assert sharing.access_rules[0].resource == "workspace:team_project"

    def test_scheduler_config(self):
        from src.l6_config.models import SchedulerConfig, ScheduleDef

        sched = SchedulerConfig(
            enabled=True,
            max_fan_out=100,
            schedules=[
                ScheduleDef(
                    id="morning_greeting",
                    cron="0 8 * * *",
                    intent="早安",
                    target="*",
                    bypass_orchestration=False,
                    priority="low",
                ),
            ],
        )
        assert sched.schedules[0].cron == "0 8 * * *"
