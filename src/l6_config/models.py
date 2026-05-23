"""L6 Configuration dataclass models.

All sections from docs/design/概要设计/L6-配置中心.md §2.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import PurePosixPath


# ═══════════════════════════════════════════════════════════════════
# Root
# ═══════════════════════════════════════════════════════════════════


@dataclass
class AppConfig:
    """Root configuration object — injected into all layers at startup."""

    adapters: AdaptersConfig
    session: SessionConfig
    concurrency: ConcurrencyConfig
    llm: LLMConfig
    pending_confirms: PendingConfirmsConfig
    rules: RulesConfig
    executor: ExecutorConfig
    dreaming: DreamingConfig
    embedding: EmbeddingConfig
    search: SearchConfig
    scheduler: SchedulerConfig
    skills: SkillsConfig
    task_regret_defaults: TaskRegretDefaultsConfig
    defaults: DefaultsConfig
    sharing: SharingConfig
    workspace_root: PurePosixPath


# ═══════════════════════════════════════════════════════════════════
# §2.2: Adapters
# ═══════════════════════════════════════════════════════════════════


@dataclass
class BotConfig:
    """Per-bot configuration within a platform adapter."""

    token: str
    role_id: str  # Required — one bot, one role
    webhook_url: str | None = None


@dataclass
class PlatformAdapterConfig:
    """Platform adapter (telegram/discord) with its bots."""

    bots: list[BotConfig] = field(default_factory=list)


@dataclass
class AdaptersConfig:
    """All adapter configurations."""

    enabled: list[str] = field(default_factory=list)  # ["telegram", "discord"]
    telegram: PlatformAdapterConfig = field(default_factory=PlatformAdapterConfig)
    discord: PlatformAdapterConfig = field(default_factory=PlatformAdapterConfig)


# ═══════════════════════════════════════════════════════════════════
# §2.3: Session / Concurrency / LLM / Rules
# ═══════════════════════════════════════════════════════════════════


@dataclass
class SessionConfig:
    """Session mode configuration."""

    mode: str = "shared"  # "shared" | "per_user"


@dataclass
class ConcurrencyConfig:
    """Concurrency limits for PlanAgent execution."""

    mode: str = "parallel"
    max_concurrent_plans: int = 3
    plan_timeout_seconds: int = 300
    plan_interrupt_grace_seconds: int = 30
    scheduled_task_priority: str = "low"  # "low" | "normal"


@dataclass
class LLMConfig:
    """LLM provider configuration."""

    provider: str = "openai"  # "openai" | "anthropic" | "deepseek"


@dataclass
class PendingConfirmsConfig:
    """Pending confirmation window configuration."""

    window_size: int = 3
    max_attempts: int = 3


@dataclass
class RulesConfig:
    """Lightweight rule engine patterns for CancelMatcher / ConfirmMatcher."""

    cancel_keywords: list[str] = field(default_factory=list)
    confirm_patterns: list[str] = field(default_factory=list)


# ═══════════════════════════════════════════════════════════════════
# §2.4: Executor (Danger Levels, Sandbox, Python)
# ═══════════════════════════════════════════════════════════════════


@dataclass
class ShellToolConfig:
    """Shell whitelist tool definition."""

    command: str
    description: str = ""
    args_schema: dict = field(default_factory=dict)
    danger_level: str = "medium"  # "denied" | "none" | "low" | "medium" | "high"
    skip_confirm: bool = False


@dataclass
class BackendDangerConfig:
    """Per-backend (mcp/shell/python) danger level defaults and overrides."""

    default: str = "medium"
    overrides: dict[str, str] = field(default_factory=dict)  # tool_name → danger_level
    tools: list[ShellToolConfig] = field(default_factory=list)  # Shell whitelist


@dataclass
class DangerLevelsConfig:
    """Danger levels for all three backends."""

    mcp: BackendDangerConfig = field(default_factory=BackendDangerConfig)
    shell: BackendDangerConfig = field(default_factory=BackendDangerConfig)
    python: BackendDangerConfig = field(default_factory=BackendDangerConfig)


@dataclass
class DockerSandboxConfig:
    """Docker sandbox configuration."""

    image: str = "sora-sandbox:latest"
    network_mode: str = "none"
    cpu_limit: str = "1.0"
    memory_limit: str = "512m"
    readonly_rootfs: bool = True


@dataclass
class SandboxConfig:
    """Execution sandbox configuration."""

    shell_timeout: int = 30
    python_timeout: int = 60
    max_output_size: int = 1048576  # 1MB
    docker: DockerSandboxConfig = field(default_factory=DockerSandboxConfig)


@dataclass
class PythonExecutorConfig:
    """Python execution backend config."""

    default: str = "high"


@dataclass
class ExecutorConfig:
    """L3 execution engine configuration."""

    danger_levels: DangerLevelsConfig = field(default_factory=DangerLevelsConfig)
    sandbox: SandboxConfig = field(default_factory=SandboxConfig)
    python: PythonExecutorConfig = field(default_factory=PythonExecutorConfig)


# ═══════════════════════════════════════════════════════════════════
# §2.5: Dreaming / Embedding / Search
# ═══════════════════════════════════════════════════════════════════


@dataclass
class Stage2Config:
    """Dreaming Stage 2 (LLM summarization) configuration."""

    enabled: bool = True
    daily_token_budget: int = 10000
    llm_model: str = "deepseek-v3-lite"
    max_concurrent_stage2: int = 3


@dataclass
class TriggerConfig:
    """Dreaming trigger configuration."""

    cron_schedule: str = "0 3 * * *"
    idle_threshold_minutes: int = 30
    memory_pressure_threshold: int = 20


@dataclass
class ArchiveConfig:
    """Memory archive configuration."""

    ttl_days: int = 365


@dataclass
class DreamingConfig:
    """Dreaming / memory compression pipeline configuration."""

    stage2: Stage2Config = field(default_factory=Stage2Config)
    trigger: TriggerConfig = field(default_factory=TriggerConfig)
    archive: ArchiveConfig = field(default_factory=ArchiveConfig)


@dataclass
class EmbeddingConfig:
    """Vector embedding model configuration."""

    model: str = "shibing624/text2vec-base-chinese"
    dim: int = 384
    batch_size: int = 32


@dataclass
class HybridSearchConfig:
    """Hybrid search (vector + BM25) configuration."""

    vector_weight: float = 0.7
    rrf_k: int = 60
    candidate_pool_size: int = 50


@dataclass
class SearchConfig:
    """Memory search configuration."""

    hybrid: HybridSearchConfig = field(default_factory=HybridSearchConfig)


# ═══════════════════════════════════════════════════════════════════
# §2.6: Scheduler
# ═══════════════════════════════════════════════════════════════════


@dataclass
class ScheduleDef:
    """Single cron schedule definition."""

    id: str = ""
    cron: str = ""
    intent: str = ""
    target: str = "*"  # "*" | "user:<id>" | "session:<key>" | "role:<id>"
    bypass_orchestration: bool = False  # True = Type A (direct to L4/L6)
    priority: str = "low"  # "low" | "normal"


@dataclass
class SchedulerConfig:
    """L5 scheduler configuration."""

    enabled: bool = True
    max_fan_out: int = 100
    schedules: list[ScheduleDef] = field(default_factory=list)


# ═══════════════════════════════════════════════════════════════════
# §2.7: Skills
# ═══════════════════════════════════════════════════════════════════


@dataclass
class SkillsConfig:
    """Skills Registry configuration."""

    enabled: bool = True
    scan_paths: list[str] = field(default_factory=list)
    auto_reload: bool = False  # v1 always false
    naming_conflict: str = "error"  # "error" | "warn" | "first_wins"


# ═══════════════════════════════════════════════════════════════════
# §2.8-2.9: Task Regret / Defaults
# ═══════════════════════════════════════════════════════════════════


@dataclass
class TaskRegretDefaultsConfig:
    """Task regret level defaults per task type.

    Keys must match src.common.enums.TaskType values.
    """

    search: str = "none"
    code_generation: str = "low"
    file_operation: str = "medium"
    external_api: str = "high"
    payment: str = "high"
    shell_free_mode: str = "high"
    python_free_mode: str = "high"


@dataclass
class DefaultsConfig:
    """System-wide defaults (overridable by user preferences in L4 M2)."""

    user_quick_cancel_mode: bool = False


# ═══════════════════════════════════════════════════════════════════
# §3: Sharing (identities + access_rules)
# ═══════════════════════════════════════════════════════════════════


@dataclass
class IdentityConfig:
    """Cross-platform user identity mapping."""

    platform_ids: list[str] = field(default_factory=list)  # ["tg:123", "dc:456"]
    display_name: str = ""


@dataclass
class AccessMember:
    """Access rule member entry."""

    identity: str
    from_: str = "*"  # Mapped to 'from' in YAML — "dc:guild_111/channel_dev", "*"
    access: str = "read_only"  # "read_only" | "read_write" | "execute"


@dataclass
class AccessRule:
    """Cross-session sharing rule."""

    resource: str = ""
    description: str = ""
    path: str = ""
    conflict_strategy: str = "optimistic"
    members: list[AccessMember] = field(default_factory=list)


@dataclass
class SharingConfig:
    """Identity mapping and cross-session access rules."""

    identities: dict[str, IdentityConfig] = field(default_factory=dict)
    access_rules: list[AccessRule] = field(default_factory=list)
