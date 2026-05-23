# Sora Assistant

七层个人助理系统 — Python asyncio MVP

## 项目简介

Sora Assistant 是一个**七层模块化个人助理系统**，受 OpenClaw 架构启发，以 `asyncio` 为并发核心，支持单进程直连与多进程 UDS+JSON IPC 两种部署模式。

### 它能做什么

- **多渠道接入**：统一的消息标准化层，通过 SessionKey 模型将 Telegram、Discord 等渠道的消息归一化为标准格式，对话/群聊/话题/频道四种会话类型一视同仁。
- **智能意图分析**：内置 RuleBasedIA 规则引擎，支持 9 种消息语义关系（续接/确认/顺序/暂停/取消/覆盖/合并/追加/独立），自动管理多任务并行的会话状态机。
- **安全执行引擎**：11 个内置 Shell 工具，路径沙箱隔离 + HITL（Human-in-the-Loop）确认机制，可配置的安全拦截规则。
- **四层记忆系统**：M0 会话级 → M1 用户级 → M2 长期记忆 → M3 审计日志，支持 RAG 检索和 Dreaming 后台记忆整理管线。
- **定时任务调度**：Cron 驱动的会话 fan-out，定时触发记忆压缩、规则学习等后台任务。
- **配置驱动**：YAML + 环境变量统一配置，启动时注入各层。

### 设计哲学

项目遵循 16 条核心设计原则（见 [`docs/design/设计原则.md`](docs/design/设计原则.md)），强调**关注点分离、最小依赖、显式优于隐式**。七层架构中 L4（记忆管理）是横切关注点，L0（基础服务）是全局注册中心——Agent 树关系、工作区路由、活跃会话列表均由 L0 统一管理。

### 当前状态

v1 MVP 已实现全部七层核心逻辑（单进程 asyncio + 内存存储），199 个测试用例覆盖每层。规则 IA 为关键词驱动（无 LLM 依赖），MCP/Python 后端为 stub 占位。详见 [`docs/design/概要设计/状态追踪.md`](docs/design/概要设计/状态追踪.md)。

## 快速开始

```bash
# 安装依赖
pip install pytest pytest-asyncio pyyaml

# 跑测试
python -m pytest tests/ --asyncio-mode=auto -v

# 启动（交互式 Demo）
python -m src.main --config config.test.yaml --demo

# 指定配置文件
python -m src.main --config config.yaml
```

## 架构总览

```
 L6 配置中心 ──→ 各层启动时注入
 L1 多渠道网关 ──→ 消息标准化 ──→ 队列投递
 L2 Agent中枢 ──→ IA意图分析 ──→ 会话状态机 ──→ 任务调度
 L3 执行引擎 ──→ 11个内置工具 ──→ 沙箱执行 ──→ HITL确认
 L4 记忆管理 ──→ M0~M3四层记忆 ──→ 审计日志
 L5 定时调度 ──→ cron触发 ──→ 会话fan-out
 L0 基础服务 ──→ Agent注册树 ──→ 工作区路由
```

| 层 | 模块 | 职责 | 状态 |
|---|------|------|:--:|
| L0 | `src/l0_base/` | Agent 树注册中心，工作区路径管理 | ✅ |
| L1 | `src/l1_gateway/` | Telegram/Discord 适配器，SessionKey 构造 | ✅ |
| L2 | `src/l2_orchestrator/` | RuleBasedIA，会话状态机，9 种消息关系 | ✅ |
| L3 | `src/l3_executor/` | 11 个内置 Shell 工具，HITL 确认，安全拦截 | ✅ |
| L4 | `src/l4_memory/` | M0–M3 记忆层，审计日志，用户偏好 | ✅ |
| L5 | `src/l5_scheduler/` | Cron fan-out，target 过滤 | ✅ |
| L6 | `src/l6_config/` | YAML + env var 配置加载与校验 | ✅ |

## 项目结构

```
sora_asistant/
├── config.yaml                 # 默认配置
├── config.test.yaml            # 测试配置（无需环境变量）
├── src/
│   ├── main.py                 # 统一入口，串联全部 7 层
│   ├── common/                 # SessionKey, enums, 基础 dataclass
│   ├── l0_base/                # L0: Registry
│   ├── l1_gateway/             # L1: Adapters
│   ├── l2_orchestrator/        # L2: MainAgent + RuleBasedIA
│   ├── l3_executor/            # L3: ExecutionEngine + 11 tools
│   ├── l4_memory/              # L4: MemoryService
│   ├── l5_scheduler/           # L5: SchedulerManager
│   └── l6_config/              # L6: ConfigLoader + models
├── tests/                      # 199 tests (每层独立)
└── docs/
    ├── design/                 # 概要设计 + 详细设计 + 设计原则
    ├── analysis/               # Ralph Loop 分析报告
    └── history/                # 设计讨论记录
```

## 开发命令

```bash
# 全部测试
pytest tests/ --asyncio-mode=auto -v

# 单层测试
pytest tests/test_l0_base.py -v --asyncio-mode=auto
pytest tests/test_l3_executor.py -v --asyncio-mode=auto

# 交互式 Demo
python -m src.main --config config.test.yaml --demo

# 详细日志
python -m src.main --config config.test.yaml --demo --verbose
```

## v1 范围

- 单进程 asyncio，内存存储
- 规则 IA（无 LLM，关键词驱动）
- Shell 后端 11 个工具（MCP/Python stubbed）
- Telegram/Discord 适配器 stub（无真实 SDK）
- 无热加载，无向量数据库，无多进程 IPC

详见 `docs/design/概要设计/` 和 `docs/design/设计原则.md`（16 条核心原则）。
