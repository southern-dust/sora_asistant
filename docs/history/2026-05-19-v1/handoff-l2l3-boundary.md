# Handoff: L2↔L3 边界设计与 L3 执行引擎架构

> 用于新会话的自主调研和闭环。粘贴此文档到新会话后，AI Agent 应能独立完成 L2↔L3 边界的设计决策，并将结论写回对应文档。

---

## 0. 项目概要

正在设计一个**六层个人助手系统**（类 OpenClaw），语言目标 Python（asyncio），部署方式为单进程起步、多进程就绪。目前处于**架构设计阶段**，**没有源代码**。

### 六个层级

| 层 | 职责 | 当前状态 |
|----|------|---------|
| L1 多渠道接入网关 | Telegram + Discord 适配器设计已完成 (§2.13)；BaseAdapter + StandardMessage + session_key 模型 | ✅ 已设计 (§2.13) |
| **L2 Agent 编排中枢** | 消息路由 → 会话状态机 → 任务调度 → Agent 运行时；IA(IntentAnalyzer) 分析消息关系；子Agent 链式委派 | **核心已定稿** |
| **L3 安全执行引擎** | MCP/Shell/Python 沙箱执行，HITL 确认 | **当前讨论焦点** |
| L4 记忆管理 | 短期/长期/RAG/Dreaming，横切所有层 | 接口已定，Dreaming 策略已设计 (§2.14) |
| L5 定时任务调度 | Cron 事件注入 L2 队列 | 待设计 |
| L6 配置中心 | YAML + 环境变量，启动注入各层 | 配置 schema 已定义 (§2.12) |

### 文档位置（所有文件在 workspace 根目录）

| 文件 | 内容 | 用途 |
|------|------|------|
| `架构设计.md` | 最高权威设计文档，含所有已定稿设计 | 最终参考 |
| `架构设计-讨论状态.md` | 活文档：已决策清单、待讨论问题、依赖分析 | 快速查阅状态 |
| `架构设计记录-历史文件.md` | 完整对话历史（迭代演化过程） | 需要决策依据时查阅 |
| `AGENTS.md` | 给 AI 助手的项目上下文说明 | 项目介绍 |
| `handoff-l2l3-boundary.md` | **本文件** — 当前焦点问题的交接文档 | 手把手交接 |

---

## 1. 已定稿的设计（新 Agent 必须了解的上下文）

**这些是已锁定的设计决策，不要重新讨论。**

### L2 核心结构（已定稿）

```
两条并发协程:
  _consume_inbound()  →  drain inbound_queue → 调 IA → send reply → handle relations
  _consume_notifications() → 处理子Agent完成通知

IA (IntentAnalyzer) 是函数调用（await），不是子Agent任务。
状态机: IDLE / WAITING_ANALYSIS / WAITING_SUBTASK / WAITING_INTERRUPT（无 WAITING_CONFIRM）
```

### 消息关联模型（7 种关系）

CONFIRM / MERGE / ADD_ON / SEQUENTIAL / OVERRIDE / CANCEL / INDEPENDENT

IA 输出 `reply: Dict[str,str]` + `relationships: List[MessageRelation]`。MainAgent 只按路由表执行。

### pending_confirms 滑动窗口

统一管理三种确认来源：`cancel_rule` / `planagent` / `l3`。窗口大小 L6 配置（默认 3），不阻塞状态机。IA 消歧提问不进 pending_confirms，通过 `reply` 直接交互。

### pending_confirms 超时策略（已初步设计，待定稿）

- 每个 pending item 独立计时器
- 超时 → 重问（attempt_count++）
- 最大尝试次数耗尽 → 自动过期，移除窗口
- confirm 类型过期 → 默认拒绝（CANCEL 不执行）；clarify 类型过期 → 放弃澄清

### 中断处理（已定稿）

- 用户驱动中断：OVERRIDE → 中断+Spawn（amendable? 复用/重建）；CANCEL → 确认→Cascade
- 中断嵌套队列（后到优先，CANCEL > OVERRIDE）
- SAVE_PARTIAL 逐级保存任务树状态
- 非用户中断来源（timeout/shutdown/crash）共享同样的 Cascade 机制

### 其他已定稿的

- Agent 状态持久化：文件系统 `~/.assistant/states/{conv_id}/` 存运行时状态
- L4 接口：MemoryService ABC（save_short_term / get_working_memory / search_long_term / write_audit_log）
- 规则学习管道：L5 触发 RuleLearner(LLM) → 分析差异日志 → 候选规则 → 分级审核 → L6 热加载

---

## 2. 当前未解决的开放问题

> ⚠️ **本节内容已解决。** 以下 2.1-2.4 节所列的所有开放问题已在 `架构设计.md §3`（L3 安全执行引擎详细设计）中完整解决：
> - **2.1 L2↔L3 关系** → §3.2-3.4（三后端路由、ActionRequest/ActionResult 协议、工具 Schema 传递）
> - **2.2 兼容层问题** → §3.2（薄兼容层策略：不追求完美统一抽象，按 backend 字段区分）
> - **2.3 Skills/Tools/Prompts 归属** → §3.6（Tools 归 L3, Skills 归 L2, Prompts 归 L2）
> - **2.4 信息边界** → §3.4（L3 不持有对话状态，仅维护易失执行上下文）
> 
> 本节保留作为历史记录，不再代表当前设计状态。

### 2.1 L2↔L3 关系问题（主要焦点）

**核心问题：L3 承载三种完全不同的执行模式，它们如何与 L2 对接？**

#### 三种执行模式

| 模式 | 说明 |
|------|------|
| **MCP 协议** | Model Context Protocol，C/S 架构，支持 tools/list（工具发现）、tools/call（工具调用）、streaming、session、notifications |
| **Function Calling** | LLM 输出格式约定（OpenAI JSON Schema），无状态，每次调用独立，无 discovery |
| **Shell/Python 执行** | 在沙箱（Docker/gVisor/子进程）中执行代码，stdout/stderr 返回，进程级生命周期 |

#### L2 Agent 如何获取并调用这些工具？

现有设计说"L2 子Agent 生成 ActionRequest → 交给 L3 执行"，但细节缺失：

1. **工具发现**：PlanAgent 等 L2 Agent 怎么知道当前有哪些工具可用？MCP Server 的 tools 列表是动态的（可以随时增删），Function Calling 的 schema 是静态传入的，Shell 没有 schema。
2. **调用形式**：L2 Agent 调用工具时是"LLM 原生 function call（tool_use）→ L3 拦截执？"还是"L2 Agent 主动构造 ActionRequest → L3 执行"？
3. **Schema 传递**：如果 L2 Agent 的 LLM 需要通过 system prompt 知道工具 Schema 才能发出 function call，那么 MCP 的 tools/list 返回的 schema 怎么注入到 L2 的 LLM context 中？

#### 需要决策的方向

**方向 A：L3 作为"路由层"（推荐）**
- L2 知道自己在调用 MCP 还是 FC 还是 Shell（通过 action.type 区分）
- L3 统一层做：路由分发 + 安全拦截（分级确认）+ 审计日志
- 每个后端保留自己的语义（MCP 的 streaming/session 不被抽象抹平）

**方向 B：L3 作为"抽象层"**
- L2 不知道后端是什么，全部通过统一的 `ExecuteRequest`/`ExecuteResult` 接口
- 需要处理大量 `Optional` 字段来容纳不同后端的能力差异
- 风险：MCP 的高级能力（streaming/session/discovery）会被抽象层削弱

### 2.2 兼容层问题

**问题：是否需要一个独立于具体库的兼容层？**

核心矛盾：
- MCP 协议有具体的 Python SDK（`mcp` 包），Function Calling 随 LLM SDK（`openai`/`anthropic` 等），Shell 执行依赖 `subprocess`/`docker`
- 直接使用这些库会直接耦合 L3 与具体实现
- 抽象一层又面临"统一接口泄漏语义"的问题

需要设计一个**薄的兼容层策略**，平衡"不耦合库"和"不损失语义"。

### 2.3 Skills/Tools/Prompts 的归属问题

**问题：Prompt、Skills、"工具"三者是什么关系？**

现有分析：

| 类型 | 做什么 | 谁消费 | 归属层 |
|------|--------|--------|--------|
| **System Prompt** | 定义 Agent 角色和行为规则 | L2 的 LLM（注入 context） | L2 配置 |
| **Skill（纯指令型）** | 如"回答数学问题要展示推导过程" — 就是 prompt 片段 | L2 的 LLM（注入 context） | L2 配置 |
| **Skill（含工具型）** | 如"你会一个 Python 数据分析脚本" — 指令部分进 prompt，可执行部分注册为工具 | 指令→L2，工具→L3 | **跨层复合体** |
| **MCP Tools** | 可通过 tools/list 发现的远程调用能力 | L3 执行 | L3（注册到 L2） |
| **MCP Resources** | 可通过 resources/read 读取的数据 | L2（类似 RAG） | 跨层 |
| **MCP Prompts** | MCP Server 定义的可加载 prompt 模板 | L2（类似 Skill） | 跨层 |

未解决的问题：
- 需要一个"技能注册表"来管理 Skills 的指令部分和工具部分吗？
- MCP Resources 和 MCP Prompts 应该由 L2 直接消费（不需要经过 L3），那 L3 的定义是否应该缩小为"纯执行引擎"？

### 2.4 L2↔L3 信息边界

**问题：L2 和 L3 各自持有哪些上下文？哪些是共享的？**

| 信息 | 应属于 | 原因 |
|------|--------|------|
| 用户对话历史 / 记忆 | **L2 独占** | L3 不参与对话 |
| 会话状态机 / pending_confirms | **L2 独占** | 确认状态所有权在 L2 |
| Agent 任务树结构 | **L2 独占** | L3 只做单一执行 |
| MCP Server endpoint/token | **L3 独占** | 安全凭据不暴露给 L2 |
| 沙箱配置 / 网络策略 | **L3 独占** | 执行环境隔离 |
| 动作危险分级规则 | **L3 持有，L2 引用** | 决定是否要确认 |
| 用户 ID / 会话 ID / Trace ID | **共享** | 审计和错误追踪需要 |
| 工具 Schema 列表 | **L3 → L2 单向** | L2 Agent 需要知道可用工具才能生成调用 |
| 执行结果 | **L3 → L2 单向** | 结果用于回复生成 |

需要确认以上划分是否合理。

---

## 3. 设计任务清单

新 Agent 需要完成以下任务：

### 任务 A：调研参考实现

查询以下方向的业界做法，搜集文档和代码示例：
1. **MCP 协议的实际应用模式** — 如何将 MCP Server 的 tools/list 结果注入到 LLM context
2. **OpenClaw（原项目参照）的 L2↔L3 实现方式** — 它如何处理工具注册和执行
3. **LangChain / AutoGen / CrewAI 的工具管理系统** — 它们的"工具注册→LLM context 注入→执行"链路如何设计
4. **OpenAI Assistants API 的 function calling + code interpreter 模式** — 两个执行模式如何在同一个系统中共存

### 任务 B：设计 L3 内部架构

基于调研结果，产出 L3 的详细架构设计，涵盖：
1. L3 入口层设计：`action_dispatcher(type, payload)` 的路由逻辑
2. 安全拦截层设计：HITL 确认如何与 L2 的 pending_confirms 交互
3. 三个后端的接口定义（非完整实现）
4. 兼容层策略：是否抽象、抽象到什么程度
5. 审计日志格式

### 任务 C：设计 L2↔L3 协议

1. 定义 L2 发往 L3 的请求格式（ActionRequest 的 JSON Schema）
2. 定义 L3 返回 L2 的结果格式（ActionResult 的 JSON Schema）
3. 定义错误码和错误处理方式
4. 定义工具注册/发现协议（L3 如何将 tools 列表推送到 L2）
5. 定义流式结果的传输方式

### 任务 D：设计"技能注册表"

1. Skills 的指令部分和工具部分如何分离管理
2. MCP Resources 和 MCP Prompts 如何消费（是否需要改 L3 的定位）
3. 系统 Prompt 的层级结构（全局 prompt → 角色 prompt → Skill prompt）

### 任务 E：写入设计文档

将最终设计结论写入：
1. `架构设计.md` — 更新 §2.6 L3 执行引擎、§5 方向列表
2. `架构设计-讨论状态.md` — 更新待解决/已解决方向

---

## 4. 关键约束与偏好

- **Layer 归属明确**：L2 = 编排 + Agent 运行时；L3 = 纯执行，不参与对话决策
- **安全优先**：所有外部执行（MCP/FC/Shell）必须经过安全拦截层
- **确认状态所有权在 L2**：L3 不保存任何 pending_confirms 状态
- **不要过早抽象**：不追求"完美统一接口"，接受后端的语义差异
- **Python asyncio**：最终实现语言，设计时应考虑异步兼容性
- **无源代码**：当前是纯设计阶段，不需要实现代码，只需要接口定义和架构描述

---

## 5. 推荐的调研和分析方法

1. **先读设计文档**：`架构设计.md`（全部）、`架构设计-讨论状态.md`（全部）、`架构设计记录-历史文件.md`（重点关注 §191-231 关于 L2-L3 边界的讨论）
2. **查阅外部参考**：MCP 官方规范、OpenClaw 架构（如果可获取）、LangChain/OpenAI 工具系统
3. **产出分析文档**：对比三种后端模式的异同，分析抽象层可行性
4. **设计方案**：基于约束条件，产出 L3 架构设计方案
5. **写入文档**：结论写回 `架构设计.md` 和 `架构设计-讨论状态.md`

---

## 6. 启动 Prompt（可直接粘贴到新会话）

```
你是一个架构设计师。接手的项目是一个六层个人助手系统（设计阶段，无代码）。
请先阅读 workspace 根目录下的以下文件：

1. `架构设计.md` — 主设计文档，了解全貌
2. `架构设计-讨论状态.md` — 当前讨论状态和待解决问题
3. `handoff-l2l3-boundary.md` — **焦点问题的详细交接文档**

核心任务：解决 L2↔L3 边界问题。L3 需要承载 MCP 协议、Function Calling、Shell/Python 执行三种模式，当前设计对 L2 Agent 如何发现和调用这些工具、L2↔L3 的消息协议、工具兼容层策略都没有明确规定。

请在调研后完成：
1. 设计 L3 内部架构（路由+安全+三个后端）
2. 定义 L2↔L3 协议（ActionRequest/ActionResult 格式）
3. 定义工具注册/发现机制
4. 设计 Skills/Tools/Prompts 的归属和注册表
5. 将最终结论写入 `架构设计.md`（新增/修改章节）和 `架构设计-讨论状态.md`（更新状态）

关键约束：
- L3 不参与对话决策，确认状态所有权在 L2
- 不追求完美统一抽象，接受三种后端的语义差异
- 安全的优先级高于抽象的优雅
- Python asyncio 是最终实现语言
```

---

*本文档由 2026-05-17 的架构讨论生成；2026-05-18 更新状态标注——§2 开放问题已解决（见 `架构设计.md §3`）。焦点：L2↔L3 边界、L3 执行引擎设计、Skills/Prompts 归属。*
