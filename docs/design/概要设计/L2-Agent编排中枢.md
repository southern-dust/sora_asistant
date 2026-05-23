# L2 — Agent 编排中枢 概要设计

> **对应架构**：第 2 层  
> **详见总文档**：[架构总设计.md](./架构总设计.md)

---

## 1. 职责定义

L2 是系统的**核心大脑**，负责：

1. **消息路由** — 从 L1 队列消费标准化消息，按 `session_key` 路由到对应 MainAgent
2. **意图分析** — 通过 IA (IntentAnalyzer) 理解用户消息的意图和与活跃任务的关系
3. **任务调度** — 管理 Agent 生命周期，spawn/取消子 Agent
4. **会话状态管理** — 维护会话状态机，管理 pending_confirms 确认窗口
5. **记忆守门** — 唯一有权写入 L4 用户记忆的层

---

## 2. MainAgent 内部结构

### 2.0 L2→L1 回复构造流程

MainAgent 负责从 IA 输出构造 L1 所需的 `MessageContent` + `Target`，再调用 L1 的 `send_message()`：

```
IA 输出 reply: {"<message_id>": "<回复文本>"}
  │
  ▼
MainAgent.send_reply():
  1. 从 StandardMessage 获取路由信息（adapter_name, room_id, sub_room, user_id）
  2. 构造 Target(adapter_name, room_id, sub_room, user_id)
  3. 构造 MessageContent:
     - text: IA 输出的 reply 文本
     - parse_mode: "markdown"（默认，L6 可配）
     - reply_to_msg_id: StandardMessage.message_id（引用回复）
     - is_placeholder: True（若预估延迟 > 2s，先发占位 "⏳"）
  4. L1.send_message(target, content) → SendResult
```

> MainAgent 持有 session_key，可据此定位到创建该 session 的 L1 Adapter 实例。

```
MainAgent (每会话一个实例)
│
├── 两条并发协程（asyncio.gather）：
│
├── _consume_inbound()         ← 用户消息从 inbound_queue 来
│   │  _drain_inbound() → 规则检查(hints) → IA.analyze()
│   │  → send_reply() → handle_relations()
│   │
│   └── IA 是函数调用（await），不是子 Agent 任务
│       IA 运行期间新消息自然堆积在 Queue 中
│       每条用户消息都有 reply（先回复再执行关系）
│
├── _consume_notifications()   ← 子 Agent 完成通知从 notify_queue 来
│   │  plan_result → spawn ResponseComposer
│   │  clarify_req → pending_confirms
│   │  response_result → 发送 + L4.save()
│
├── 核心状态（MainAgent 持有，IA 不直接访问）：
│   ├── session_state:   IDLE | WAITING_ANALYSIS | WAITING_SUBTASK | WAITING_CONFIRM | INTERRUPTING | SUSPENDED
│   ├── active_tasks:    dict[task_id, Task]                      ← 活跃任务
│   ├── paused_tasks:    dict[task_id, PausedTask]                ← 暂停任务（NEW）
│   ├── pending_confirms: deque[PendingConfirm]                   ← 待确认滑动窗口
│   ├── pending_interrupts: deque[Interrupt]                      ← 中断队列
│   ├── cancel_matcher / confirm_matcher                          ← 轻量规则引擎
│   └── pending_spawn_queue: deque                                ← 排队任务
│
└── _handle_relation(rel) → 路由表驱动执行
    RESUME → _resume_router（NEW: 加载 state_snapshot → TASK_REQUEST）
    CONFIRM → _confirm_router
    MERGE   → 注入消息到 PlanAgent
    ADD_ON  → spawn PlanAgent (可并行)
    SEQUENTIAL → 排队，等上游完成
    OVERRIDE → INTERRUPT + Spawn (amendable? 复用: 重建)
    CANCEL   → 检查 has_side_effects → 确认? → Cascade
    PAUSE    → INTERRUPT(SAVE_PARTIAL) → paused_tasks（NEW: 不丢弃）
    INDEPENDENT → spawn PlanAgent (并行)
```

### 2.1 会话状态机（6 个状态）

```
                    ┌──────────────────┐
                    │       IDLE        │
                    └────────┬─────────┘
                             │ 收到消息
                             ▼
                    ┌──────────────────┐
     _drain_inbound │ WAITING_ANALYSIS  │ IA 执行中
                    └────────┬─────────┘
                             │ IA 输出关系
                 ┌───────────┼───────────┐
                 ▼           ▼           ▼
    spawn PlanAgent   直接回复        INTERRUPT
                 │           │     (OVERRIDE/CANCEL/PAUSE)
                 │           │           │
                 ▼           ▼           ▼
         ┌──────────┐  ┌──────┐  ┌──────────────┐
         │ WAITING  │  │ IDLE │  │ INTERRUPTING │
         │_SUBTASK  │  └──────┘  └──────┬───────┘
         └────┬─────┘                   │ 所有 ACK 收齐
              │ 子 Agent 完成或          ▼
              │ pending_confirms    ┌──────────┐
              ▼                     │  IDLE /  │
         ┌──────────────┐          │ 新任务   │
         │WAITING_CONFIRM│ ←── 确认窗口激活     │
         └──────┬───────┘          └──────────┘
              │ CONFIRM 回复
              ▼
          执行 pending 操作

     空闲超时 → SUSPENDED ──(新消息)──→ IDLE
```

> 共 6 个会话级状态。PAUSE/RESUME 控制的是**任务级状态**（TaskStatus），不影响会话状态机。WAITING_CONFIRM 在 pending_confirms 窗口非空时激活，窗口清空后自动退出（转为 WAITING_SUBTASK 或 IDLE）。详细转换条件与约束见 [§10.1](#101-会话级状态机mainagent)。

### 2.2 pending_confirms 滑动窗口

```python
class ConfirmType(str, Enum):
    """确认类型"""
    CONFIRM = "confirm"     # 需要 accept/reject 的确认
    CLARIFY = "clarify"     # 需要 answer 的澄清


class ConfirmSource(str, Enum):
    """确认来源"""
    CANCEL_RULE = "cancel_rule"   # MainAgent 取消确认
    PLANAGENT = "planagent"       # PlanAgent 澄清请求
    L3 = "l3"                     # L3 HITL 确认


class ConfirmStatus(str, Enum):
    """确认状态"""
    PENDING = "pending"
    ANSWERED = "answered"
    EXPIRED = "expired"


@dataclass
class PendingConfirm:
    seq: int               # 窗口序号
    task_id: str | None    # 关联任务
    type: ConfirmType       # 确认类型
    source: ConfirmSource   # 确认来源
    question_text: str     # 系统问了用户什么
    status: ConfirmStatus   # 确认状态
    attempt_count: int     # 重问次数
    expires_at: datetime
```

**三种来源（仅这三类进 pending_confirms）：**

| 来源 | 场景 | 谁生成问题 | 处理方式 |
|------|------|-----------|---------|
| `cancel_rule` | 取消任务需确认 | MainAgent 模板 | accept → cascade CANCEL; reject → 恢复 |
| `l3` | L3 危险操作需确认 | L3 子 Agent | accept → 重新 execute(带令牌); reject → 取消 |
| `planagent` | PlanAgent 需用户补充信息 | PlanAgent (CLARIFY_REQ) | answer → CLARIFY_RESP 回传 |

> **IA 消歧提问不进 pending_confirms** — IA 通过 `reply` 直接提问，`system_last_said` 为下一轮提供匹配上下文。

### 2.3 任务状态与 Agent 基类（NEW）

任务状态与会话状态是**两层独立概念**。会话状态追踪 MainAgent 的当前活动，任务状态追踪每个任务自身的生命周期。

```python
class TaskStatus(Enum):
    """任务级状态 — 由 BaseAgent.status 持有。
    注意：PENDING/RUNNING/COMPLETED 与 L5 调度状态（§10）同名异义 — 此为 Agent 任务状态，L5 为 cron 触发状态。"""
    PENDING       = "pending"       # 排队中（在 pending_spawn_queue）
    RUNNING       = "running"       # 执行中（在 active_tasks）
    INTERRUPTING  = "interrupting"  # 中断级联进行中，等待子 Agent ACK
    PAUSED        = "paused"        # 暂停，保留 SAVE_PARTIAL state_snapshot（在 paused_tasks）
    COMPLETED     = "completed"     # 完成
    CANCELLED     = "cancelled"     # 终止
    FAILED        = "failed"        # 异常


class BaseAgent:
    """所有 Agent 的基类"""
    agent_id: str
    parent_agent_id: str | None
    session_key: SessionKey
    status: TaskStatus              # NEW：任务状态，由 MainAgent 在生命周期转折点写入
    ...
```

**status 的生命周期**：

```
[spawn] → PENDING → RUNNING → INTERRUPTING ─→ COMPLETED
                           │              │→ FAILED
                           │              │→ PAUSED (SAVE_PARTIAL 后)
                           │              │→ CANCELLED (DISCARD 后)
                           │
                           PAUSED → RUNNING (RESUME，加载 state_snapshot)
                                  → CANCELLED (被 OVERRIDE 或最终放弃)

pending_confirms attempt_count 耗尽 → 关联任务自动 INTERRUPT(SAVE_PARTIAL) → PAUSED
```

**status 写入者**：MainAgent 拥有所有状态写入权（spawn/destroy/interrupt/resume）。子 Agent 只读自己的 status 用于内部判断（如 `INTERRUPTING` 时拒绝新 TASK_REQUEST）。

**paused_tasks 存储**：
```python
@dataclass
class PausedTask:
    task_id: str
    agent_type: AgentType         # AgentType 枚举（PLAN / SUB）
    state_snapshot: dict         # SAVE_PARTIAL 返回的完整状态树（递归 InterruptAck）
    intent: str                  # 原始意图
    paused_at: datetime
    paused_reason: str           # "user_pause" | "attempt_exhausted" | "timeout"
```

---

## 3. IA (IntentAnalyzer) 意图分析器

### 3.1 设计原则

IA 是**无状态的临时子 Agent**（函数调用，非持久 Agent）。MainAgent 每次调用 IA 时构建完整上下文快照，IA 分析完后销毁。

**核心原则**：
- **IA 是提示词指引，非代码强制** — 关系判断逻辑写在 IA 系统提示词中，MainAgent 代码只校验类型枚举
- **规则→hints→IA 联合分析** — 轻量规则（CancelMatcher/ConfirmMatcher）不独立决策，输出变为 IA 的 hints
- **每条消息必有 reply** — 保证用户永远收到反馈

### 3.2 IA 上下文（9 大模块）

```python
@dataclass
class UserMessage:
    """StandardMessage 的精简视图，供 IA 上下文使用。"""
    message_id: str
    text: str | None
    user_id: str                    # 发送者 ID（永不为 None）
    timestamp: float
    source: str                     # "user" | "scheduled"
    attachments: list[Attachment]

@dataclass
class TaskSummary:
    """活跃任务的精简摘要。"""
    task_id: str
    intent: str                     # 原始意图描述
    task_type: str | None           # TaskType 枚举值（可选）
    status: str                     # TaskStatus 枚举值
    progress_note: str | None       # 最近一次 PROGRESS 摘要
    started_at: float

@dataclass
class PausedTaskSummary:
    """暂停任务的精简摘要。"""
    task_id: str
    intent: str
    paused_reason: str              # "user_pause" | "attempt_exhausted" | "timeout"
    paused_at: float
    progress_note: str | None       # SAVE_PARTIAL 中的进度摘要

@dataclass
class Turn:
    """近期完整对话轮次（不含 PROGRESS）。"""
    role: str                       # "user" | "assistant"
    content: str
    timestamp: float
    metadata: dict = field(default_factory=dict)  # 可含 tool_calls, relation_type 等

@dataclass
class IAHints:
    """轻量规则引擎 + L1 元数据，作为 IA 分析的辅助信号。
    IA 不依赖 hints 做最终决策，hints 仅作为分类参考。"""
    potential_cancel: bool | None = None         # CancelMatcher 判定: 用户消息是否匹配取消关键词
    potential_confirm: bool | None = None         # ConfirmMatcher 判定: 用户消息是否匹配确认模式
    cancel_keywords_matched: list[str] = field(default_factory=list)  # 命中的取消关键词列表
    adapter_hints: dict = field(default_factory=dict)  # L1 平台元数据（chat_type, user_name 等），与 StandardMessage.adapter_hints 语义一致
    memory_degraded: bool = False                # L4 完全不可用时为 True，IA 应优先使用 CONFIRM 确认意图

@dataclass
class IAContext:
    session_key: SessionKey
    pending_messages: list[UserMessage]        # ① 排空 inbound_queue 的全部消息 (≤20)
    active_tasks: list[TaskSummary]            # ② 活跃任务摘要 (≤5，事实而非判断)
    paused_tasks: list[PausedTaskSummary]      # ③ 暂停任务摘要（NEW，用于 RESUME 判断）
    previous_messages: list[UserMessage]       # ④ 上一批消息原文
    system_last_said: str                      # ⑤ 系统上一轮回复
    recent_turns: list[Turn]                   # ⑥ 近期完整对话历史 (≤10，不含 PROGRESS)
    hints: IAHints                             # ⑦ 轻量规则 + L1 adapter_hints
    pending_confirms: list[PendingConfirm]     # ⑧ 待确认窗口
    dream_context: DreamContext | None         # ⑨ Dreaming 压缩产物（可选）
```

### 3.3 IA 输出格式

```python
{
    "reply": {                    # 必填：为每条 pending_message 生成回复
        "<message_id>": "<回复文本>",
        ...
    },
    "relationships": [            # 可为空 []
        {
            "type": "<关系类型>",    # RESUME/CONFIRM/PAUSE/MERGE/.../INDEPENDENT（9 种）
            "target_task_ids": [...], # 一对多支持；RESUME/PAUSE 必填
            "message_summary": "...",
            "confirm": {"seq": N, "action": "accept|reject|answer"},  # 仅 CONFIRM
            "amendable": true|false  # 仅 OVERRIDE
        },
        ...
    ]
}
```

---

## 4. 消息关联模型（9 种语义关系）

IA 按优先级顺序（9 步决策）判断关系类型：

```
0. 是否指向已 PAUSED 的任务？         → RESUME       ← NEW（最优先）
   └─ 若同时包含参数修改（如"继续查航班去北京"）→ RESUME + parameter_updates
1. 是否回答 pending_confirms？        → CONFIRM
2. 是否需要活跃任务输出作输入？        → SEQUENTIAL
3. 是否有暂停意图（有恢复预期）？       → PAUSE        ← NEW
4. 是否终止意图（无替代）？            → CANCEL
5. 是否替换/修正意图？                → OVERRIDE
6. 是否补充同一意图参数？              → MERGE
7. 是否与当前场景相关但无依赖？        → ADD_ON
8. 以上都不是                          → INDEPENDENT
```

> **RESUME + 参数修改**：当用户消息同时包含恢复意图和参数修改时（如"继续查航班去北京"），IA 输出 RESUME 关系并在 payload 中携带 `parameter_updates: {"destination": "北京"}`。RESUME 管道加载 state_snapshot 后合并修正参数，PlanAgent 从暂停点恢复时使用修正后的参数继续执行。

| 关系 | 定义 | 能否并行 | 是否中断 | 示例 |
|------|------|---------|---------|------|
| `RESUME` | 恢复已 PAUSED 的任务 | N/A | — | "继续查航班"（NEW） |
| `CONFIRM` | 回答 pending_confirms 的确认/澄清 | N/A | — | "确认" → accept cancel |
| `PAUSE` | 暂停任务，保留部分结果供后续恢复 | N/A | **是** | "等一下" → SAVE_PARTIAL → PAUSED（NEW） |
| `MERGE` | 同一意图的参数补全 | N/A | 否 | "查航班" + "早班的" |
| `ADD_ON` | 同场景、无依赖的新任务 | **可并行** | 否 | "查天气" (与查航班并行) |
| `SEQUENTIAL` | 依赖上游输出的新任务 | **不可** | 否 | "订酒店" (依赖航班到达) |
| `OVERRIDE` | 替换已有意图 | N/A | **是** | "改成北京" (替换上海) |
| `CANCEL` | 终止，无替代意图 | N/A | **是** | "算了不去了" |
| `INDEPENDENT` | 与所有活跃任务无关 | **可并行** | 否 | "今天天气怎么样" |

> PAUSE vs CANCEL 的区分线索（IA 提示词规则）：
> - "等一下" / "先暂停" / "待会再说" → **PAUSE**（有恢复预期）
> - "算了" / "不做了" / "取消吧" → **CANCEL**（无恢复预期）

---

## 5. Agent 运行时

### 5.1 Agent 通信协议

所有 Agent 通信采用**链式委派**：子 Agent 只与直接父 Agent 通信。辅助通过**有限事件总线**（仅 discovery 和 sys 两个 topic，MainAgent 和 PlanAgent 订阅）。

```
MainAgent
  │ TASK_REQUEST
  ▼
PlanAgent ── TASK_REQUEST ──→ SearchAgent
  │ TASK_RESULT ◄──────────
  │
  ▼
ResponseComposer → 最终回复
```

> 协议消息类型和格式详见 [架构总设计.md §4](./架构总设计.md#四agent-通信协议)。

### 5.2 PlanAgent 内部循环

```
while not done:
    steps = await llm.plan(intent)          # LLM 推理

    for step in steps:
        ┌── DOOM LOOP 检测 ──────────────────┐
        │ 连续 3 次相同 (tool, params)?       │
        │ → yes: CLARIFY_REQ 问用户           │
        │ → no:  继续                         │
        └────────────────────────────────────┘

        if step.is_sub_agent:
            child = spawn(sub_agent, task)
            result = await child.result      # TASK_RESULT
        else:
            result = await l3.execute(step)  # L3 执行

        if result == snapshot_stale:         # OCC 冲突
            break  ← 重新读 + 重新 LLM 推理
        if result == confirm_required:
            → CLARIFY_REQ → pending_confirms
```

### 5.2.1 PlanAgent spawn 子 Agent 流程

PlanAgent 按需 spawn 子 Agent（v1 深度=1，即 PlanAgent→子Agent，子Agent 不可再 spawn）。完整流程如下：

```
PlanAgent spawn 子 Agent:
  1. PlanAgent 构造 TASK_REQUEST（含 intent 子任务 + 上下文快照）
  2. PlanAgent 调用 L0.register_agent(
       child_id, plan_agent_id, session_key, AgentType.SUB, workspace_root)
     → L0 内部检查深度限制（v1: SUB 的 parent 必须为 PLAN）
     → 继承 PlanAgent 的 workspace_path
     → 若深度超限 → L0_REG_STATUS_TRANSITION_DENIED → L2 报告 L2_DEPTH_EXCEEDED
  3. 创建子 Agent 实例（BaseAgent 子类）
  4. PlanAgent 直接发送 TASK_REQUEST 给子 Agent（链式委派，不经 MainAgent 中转）
  5. await child.result → 收到 TASK_RESULT / INTERRUPT_ACK
  6. PlanAgent 调用 L0.unregister_agent(child_id)（级联注销）
```

> **通信路径**：PlanAgent ↔ 子 Agent 为**直接通信**（链式委派），不经过 MainAgent 中转。MainAgent 仅在以下场景介入：(a) 中断级联时 MainAgent 发送 INTERRUPT 给 PlanAgent，PlanAgent 负责向子 Agent 级联传播；(b) 子 Agent 的 CLARIFY_REQ 经 PlanAgent → MainAgent → 用户 → IA → CONFIRM → PlanAgent → CLARIFY_RESP 回传。

### 5.3 子 Agent 生命周期

- **惰性会话**：空闲 → suspend（状态写入文件系统），来消息 → 从 L4 + 状态文件恢复
- **崩溃恢复**：进程重启后扫描 `~/.assistant/states/` 重建任务树
- **超时**：三层超时结构（PlanAgent / 子 Agent / L3 Action），详见 §6.3

### 5.3.1 Agent 销毁标准流程

Agent 任务结束（COMPLETED / CANCELLED / FAILED）时执行统一清理流程：

```
1. MainAgent 更新子 Agent 状态：
   status → COMPLETED | CANCELLED | FAILED
   → L0.update_agent_status(agent_id, AgentStatus.TERMINATED)

2. 清理 L3 上下文：
   → L3.release_agent(agent_id)  # 清理读集、释放资源锁

3. 从 L0 注销：
   → L0.unregister_agent(agent_id)  # 级联注销所有子孙 agent

4. 归档 workspace（若适用）：
   → 将 {plan_agent_id}/ 重命名为 {plan_agent_id}_finished_{ts}/

5. 清理状态文件（可延迟）：
   → 删除 / 归档 ~/.assistant/states/{session_key.to_path()}/{agent_id}.json
```

> 第 5 步可延迟执行（如保留一段时间供调试），v1 中 PAUSED 任务的 `state_snapshot` 仍保留在 L2 状态文件中。

### 5.4 session.mode 对 MainAgent 实例化与行为的影响

L1 §5.2 定义了 `session.mode: "shared" | "per_user"`，影响 L2 MainAgent 的多方面行为：

| 维度 | shared 模式 | per_user 模式 |
|------|-----------|--------------|
| SessionKey | `(adapter, room_id, None, None, role_id, type)` — user_id=None | `(adapter, room_id, None, user_id, role_id, type)` — user_id 有值 |
| MainAgent 粒度 | 同一群聊的**所有用户共享**一个 MainAgent | 同一群聊的**每个用户独立**一个 MainAgent |
| IA 上下文 | 所有用户的 recent_turns 混合可见 | 仅当前用户的对话可见 |
| workspace 路径 | session 级（同一 room 共享） | session 级（同一 room 共享；workspace 不按 user_id 拆分） |
| L4 记忆写入 | 每条 message 标记 `author_id`；M0 按完整 SessionKey 隔离 | M0 天然按 user_id 隔离（因 SessionKey 含 user_id） |
| L4 长期记忆 | 通过 `author_id → canonical_user_id` 归属个人事实 | 通过 `user_id → canonical_user_id` 归属个人事实 |
| IA 提示词 | 注入 "群聊模式：消息来自不同用户，注意区分说话人" | 注入 "私聊模式：所有消息来自同一用户" |

> workspace 在两种模式下均按 session（room）级共享，不按 user_id 拆分为 N 份。确保同群聊内的 PlanAgent 工作区不因 per_user 模式产生重复。

---

---

## 6. 中断处理

### 6.1 中断来源与归宿

| 来源 | IA 关系 | 中断参数 | 任务归宿 |
|------|---------|---------|---------|
| 用户 OVERRIDE | OVERRIDE | SAVE_PARTIAL | 旧 → CANCELLED，新 → RUNNING（amendable? 复用: 重建） |
| 用户 CANCEL | CANCEL | DISCARD | → CANCELLED（需确认时可能 → PAUSED） |
| 用户 PAUSE | **PAUSE**（NEW） | SAVE_PARTIAL | → **PAUSED**（保留 state_snapshot，入 paused_tasks） |
| 用户 RESUME | **RESUME**（NEW） | — | PAUSED → RUNNING（加载 state_snapshot → TASK_REQUEST） |
| pending_confirms 耗尽 | 系统触发 | SAVE_PARTIAL | 关联任务 → **PAUSED** |
| 父 Agent 取消 | 内部信号 | DISCARD | → CANCELLED |
| 子 Agent 超时 | 内部信号 | — | PlanAgent LLM 决定补偿 |
| 进程关闭 | 内部信号 | SAVE_PARTIAL | 所有任务 → PAUSED（恢复后可选 RESUME） |

### 6.2 PAUSE 管道（NEW）

```
用户: "等一下"
  → IA: { type: "PAUSE", target_task_ids: [t1] }
  → MainAgent: INTERRUPT(SAVE_PARTIAL) 向 PlanAgent 树级联
   → session_state → INTERRUPTING
  → 收集完整 InterruptAck 树（含递归 state_snapshot）
  → t1 从 active_tasks → paused_tasks（创建 PausedTask）
  → 自动 reject 所有关联的 L3 类型 pending_confirms（已暂停任务不再需要 L3 HITL 确认）
  → reply: "已暂停查航班任务，随时说'继续'来恢复。"
  → session_state → IDLE（用户可发新消息，不阻塞）
```

> **PAUSE 时 pending_confirms 处理策略**：PAUSE 时自动 reject 所有 L3 类型的 pending_confirms。决策理由：(1) PAUSE 代表任务主动中断，未决确认应清理；(2) 实现简单，无需冻结计时器；(3) RESUME 后任务从保存状态重新执行，需要确认时会重新发起 HITL 请求。cancel_rule 和 planagent 类型的 pending_confirms 保留不动（它们属于 session 级别，不随任务暂停而失效）。

### 6.3 RESUME 管道（NEW）

```
用户: "继续查航班"
  → IA: { type: "RESUME", target_task_ids: [t1] }
  → MainAgent: 从 paused_tasks 加载 t1.state_snapshot
  → 向 PlanAgent 发送新 TASK_REQUEST:
      {
        intent: "查航班去上海",
        reuse_state: { plan_steps: [...], corrected_params: {...} },
        instruction: "从暂停点恢复执行"
      }
  → t1 从 paused_tasks → active_tasks，status → RUNNING
  → reply: "好的，继续之前的查航班任务。"
   → session_state → WAITING_SUBTASK
```

**RESUME after attempt_count exhausted**：`pending_confirms` 耗尽导致的 PAUSED (`paused_reason="attempt_exhausted"`) 在 RESUME 时：
- PendingConfirm.attempt_count 重置为 0
- 系统重新向用户提问（原确认问题）
- 用户回答后按正常 CONFIRM 流程处理（accept/reject/answer）

> 与 `paused_reason="user_pause"` 的 RESUME 行为一致：两者都恢复任务的原状态，差异仅在 reply 措辞（"上次的问题还没收到回答" vs "继续之前的任务"）。

### 6.4 CANCEL 确认中的 regret_level（NEW）

CANCEL 确认采用双层检查：`has_side_effects`（硬门槛）+ `regret_level`（软门槛）。

```python
def should_confirm_cancel(task: Task) -> bool:
    # 第 1 层：硬门槛 — 不可跳过
    if task.has_side_effects:
        return True
    # 第 2 层：软门槛 — 可被 quick_cancel_mode 覆盖
    if task.regret_level in (RegretLevel.MEDIUM, RegretLevel.HIGH):
        if user_prefs.quick_cancel_mode:
            return False
        return True
    return False
```

> **`user_prefs` 来源**：MainAgent 从 L4 长期记忆 M2 读取用户偏好（`type="user_preference"`），优先级高于 L6 配置的 `defaults` 段。查找顺序：(1) L4 `get_user_preference(session_key, "quick_cancel_mode")` → (2) L6 `defaults.user_quick_cancel_mode`（默认 `false`）。用户偏好通过 L4 `set_user_preference()` 写入（仅 MainAgent 有权）。详见 [L4-记忆管理.md §4 M2](./L4-记忆管理.md)。

| 字段 | 来源 | 语义 |
|------|------|------|
| `has_side_effects` | L3 执行后自动标记 | 操作是否产生了不可逆外部效果（付款、删除、API 调用） |
| `regret_level` | L6 按 task_type 预设默认值，PlanAgent 运行时上调 | 取消后的后悔成本（时间、金钱、上下文） |

**regret_level 配置**（L6 `task_regret_defaults`）：

```yaml
task_regret_defaults:
  search: none
  code_generation: low
  file_operation: medium
  external_api: high
  payment: high
```

### 6.5 中断嵌套

`_pending_interrupts` 队列管理多中断并发：
- 同一 task_id → 后到替换先到
- CANCEL > OVERRIDE 优先级
- ACK 幂等：通过 `last_interrupt_id` 去重

### 6.6 超时与错误传播

| 层级 | 超时施加者 | 超时后行为 |
|------|-----------|-----------|
| PlanAgent | MainAgent (plan_timeout_seconds, 默认 300s) | INTERRUPT → 等 ACK → 报告 partial |
| 子 Agent | PlanAgent (timeout_seconds) | INTERRUPT → PlanAgent LLM 决定补偿 |
| L3 Action | L3 Engine | 按后端 kill → 返回 timeout 状态 |

> L3 超时后行为详见 [L3-安全执行引擎.md §4.4](./L3-安全执行引擎.md)（SIGTERM → SIGKILL，自动清理，最多重试 1 次）。PlanAgent 超时后的中断流程见本章 §6.1。

---

## 7. 并发度策略

- **每会话池模型**：每会话独立 `max_concurrent_plans` 限制（默认 3）
- 达上限时，`ADD_ON`/`INDEPENDENT` 任务入 `_pending_spawn_queue` 排队
- `_consume_notifications` 通过 `task_id` 自然路由到对应任务
- 所有 PlanAgent 终止统一通过 `_release_plan_slot()` 释放槽位

---

## 8. TaskType 枚举

TaskType 由 IA（IntentAnalyzer）在分析用户意图时可选输出，用于 MainAgent spawn PlanAgent 时查找 L6 配置的 `task_regret_defaults` 预设值。

### 8.1 枚举定义

```python
from enum import Enum

class TaskType(str, Enum):
    """IA 分类的任务类型。值必须与 L6 task_regret_defaults 的键一致。"""
    TASK_SEARCH          = "search"           # 信息搜索
    TASK_CODE_GENERATION = "code_generation"  # 代码生成
    TASK_FILE_OPERATION  = "file_operation"   # 文件操作（读写/删除/重命名）
    TASK_EXTERNAL_API    = "external_api"     # 外部 API 调用
    TASK_PAYMENT         = "payment"          # 支付/交易相关
    TASK_SHELL_FREE_MODE = "shell_free_mode"  # Shell 自由模式（用户明确要求执行任意 shell）
    TASK_PYTHON_FREE_MODE = "python_free_mode" # Python 自由模式（用户明确要求执行任意 Python）
```

### 8.2 IA 输出中的 task_type

IA 在生成 `INDEPENDENT` 或 `ADD_ON` 关系时，可选择性输出 `task_type` 字段：

```python
# IA 输出示例（关系列表中的一项）
{
    "relation": "INDEPENDENT",
    "message_id": "msg_003",
    "task_type": "code_generation",  # 可选，IA 根据语义分类
    "summary": "重构 auth 模块"
}
```

**规则**：
- `task_type` 为**可选**字段。IA 不确定时可不输出，MainAgent 使用 L6 默认 regret_level
- IA 输出 `OVERRIDE`（`amendable=false`，需 spawn 新 PlanAgent）时同样可附带 `task_type`
- `MERGE` 和 `amendable=true` 的 `OVERRIDE` 不涉及 spawn 新 PlanAgent，不需要 `task_type`
- 若 IA 输出 `task_type` 但值不在 `TaskType` 枚举中，MainAgent 记录 WARNING 并使用默认值

### 8.3 regret_level 查找流程

MainAgent spawn PlanAgent 时：

```
1. task_type = IA_output.get("task_type", None)
2. if task_type and task_type in L6.task_regret_defaults:
       regret_level = L6.task_regret_defaults[task_type]
   else:
       regret_level = L6.task_regret_defaults.get("default", "medium")
3. PlanAgent(regret_level=regret_level)
```

### 8.4 与 L6 的契约

- L6 `task_regret_defaults` 的键必须是 `TaskType` 枚举值或 `"default"`
- 键名来源：`TaskType` 枚举的 `.value` 属性（即 `TaskType.TASK_SEARCH.value == "search"`）
- 详见 [L6-配置中心.md §2.8](./L6-配置中心.md)

---

## 9. Skills 注册表

Skill 是 L2 的组合策略 + LLM 提示词片段，通过 `tool_refs` 引用 L3 的 ToolDef。Skills Registry 在概要设计阶段定义核心接口与数据模型，实现细节留待详细设计。

### 9.1 SkillDef 数据类

```python
@dataclass
class SkillDef:
    name: str                       # 全局唯一标识
    description: str                # 面向 LLM 的能力描述
    trigger_condition: str | None   # 触发条件提示（供 IA/PlanAgent 匹配）
    system_prompt_fragment: str     # 注入 LLM system prompt 的指令片段
    tool_refs: list[str]            # 引用 L3 Tool 名称列表（如 "fs.file_read_with_hash"）
```

### 9.2 SkillRegistry 接口

```python
class SkillRegistry:
    def register(self, skill: SkillDef) -> None: ...
    def get(self, name: str) -> SkillDef | None: ...
    def match_by_intent(self, context: dict) -> list[SkillDef]:
        """根据当前意图上下文返回匹配的 Skills。供 PlanAgent 启动时调用。"""
    def list_all(self) -> list[SkillDef]: ...
```

### 9.3 PlanAgent 启动时 Skills 注入流程

```
PlanAgent 启动:
  1. IntentAnalyzer 输出意图 → MainAgent 确定 task_type
  2. SkillRegistry.match_by_intent(intent_context) → matched_skills[]
  3. 对每个 matched_skill:
     a. 提取 system_prompt_fragment → 拼入 LLM system prompt
     b. 提取 tool_refs → 从 L3 ToolRegistry 获取完整 ToolDef
     c. 注入 LLM tools 参数
  4. LLM 推理 → 可能调用 skill 引用的工具
```

### 9.4 Skills 注册策略

- **注册方式**：启动时从 L6 配置的 `skills.scan_paths` 扫描 `*.skill.yaml` 文件
- **生命周期**：v1 启动时一次性加载，无热加载（L6 `skills.auto_reload: false`）
- **冲突处理**：由 L6 `skills.naming_conflict` 配置控制（`"error"` / `"warn"` / `"first_wins"`）
- **归属**：Skill = L2 指令部分 + 对 L3 Tool 的引用。L2 组合，L3 执行

> Skill 本身没有直接的危险等级。PlanAgent 在生成确认请求时，聚合所有待调用工具的最高 `danger_level`。该逻辑在 L2 确认流程（§6.4）中定义。

---

## 10. L2 状态机

L2 维护两层状态机：**会话级**（MainAgent）和**任务级**（PlanAgent/子 Agent）。两层解耦：会话可同时包含多个处于不同状态的任务。

### 10.1 会话级状态机（MainAgent）

```
                        ┌──────────────────────────────────────────┐
                        │              用户消息到达                  │
                        │          _drain_inbound()                 │
                        ▼                                           │
    ┌──────┐      ┌──────────────┐      ┌──────────────┐          │
    │ IDLE │ ───→ │ WAITING_     │ ───→ │ WAITING_     │          │
    │      │      │ ANALYSIS     │      │ SUBTASK      │          │
    └──┬───┘      └──────┬───────┘      └──────┬───────┘          │
       │                 │                     │                   │
       │            IA 结果就绪            子 Agent 完成             │
       │                 │              (notify_queue)              │
       │                 ▼                     │                   │
       │          spawn / moderate /    spawn next or               │
       │          route to task           compose reply             │
       │                 │                     │                   │
       │                 └─────────────────────┘                   │
       │                                                           │
       │    ┌──────────────┐                                       │
       │    │ WAITING_     │ ← pending_confirms 新增项              │
       │    │ CONFIRM      │                                       │
       │    └──────┬───────┘                                       │
       │           │ 用户 CONFIRM 回复                              │
       │           ▼ 执行 pending 操作                              │
       │    WAITING_SUBTASK                                        │
       │                                                           │
       │    ┌──────────────┐      INTERRUPT 级联完成                │
       │    │ INTERRUPTING │ ──────────────────────────────→ IDLE  │
       │    └──────┬───────┘      或 WAITING_SUBTASK                │
       │           ▲                                               │
       │    OVERRIDE / CANCEL / PAUSE                               │
       │                                                           │
       ├──── 空闲超时 ────→ SUSPENDED ──(新消息)──→ IDLE           │
       └──────────────────────────────────────────────────────────┘
```

**状态**：

| 状态 | 含义 | 可接收的消息 |
|------|------|------------|
| `IDLE` | 无活跃任务，等待用户消息 | 全部消息（触发新 IA 分析） |
| `WAITING_ANALYSIS` | MainAgent 已调用 IA，等待 IA 返回 | 无（消息积压在 inbound_queue） |
| `WAITING_SUBTASK` | 已派发任务到 PlanAgent，等待子 Agent 完成 | CONFIRM / RESUME / PAUSE / CANCEL / OVERRIDE / INDEPENDENT / ADD_ON |
| `WAITING_CONFIRM` | `pending_confirms` 中有活跃确认项（cancel_rule / l3 / planagent） | CONFIRM / CANCEL / OVERRIDE / PAUSE |
| `INTERRUPTING` | 正在向任务树级联 INTERRUPT | 等待 INTERRUPT_ACK（新消息暂存） |
| `SUSPENDED` | 空闲超时，状态已保存到磁盘 | 首条消息触发恢复 |

**关键约束**：
- 同一时刻仅一个状态（除过渡态 INTERRUPTING 可与任意状态叠加）
- `WAITING_*` 状态下收到新 `INDEPENDENT`/`ADD_ON` → 若并发度未满，直接 spawn 新 PlanAgent；否则入队
- `pending_confirms` 在 WAITING_CONFIRM 激活时是滑动窗口：新确认请求追加，已确认的移出，窗口为空时自动退出 WAITING_CONFIRM

### 10.2 任务级状态机（PlanAgent / 子 Agent）

任务状态由 `TaskStatus` 枚举定义（已在本章 §5.1 定义）：

```
                    MainAgent 派发
                    TASK_REQUEST
    ┌─────────┐ ─────────────────→ ┌─────────┐
    │ PENDING │                    │ RUNNING │
    └─────────┘                    └────┬────┘
                                       │
              ┌────────────────────────┼────────────────────────┐
              │                        │                        │
              ▼                        ▼                        ▼
        ┌──────────┐           ┌──────────────┐          ┌─────────┐
        │ COMPLETED│           │ INTERRUPTING │          │ FAILED  │
        └──────────┘           └──────┬───────┘          └─────────┘
                                     │
                   ┌─────────────────┼─────────────────┐
                   │                 │                 │
                   ▼                 ▼                 ▼
             ┌─────────┐      ┌─────────┐      ┌──────────┐
             │CANCELLED│      │ PAUSED  │      │ RUNNING  │
             └─────────┘      └────┬────┘      │(amended) │
                                  │            └──────────┘
                             RESUME 触发
                             MainAgent 加载
                             state_snapshot
                                  │
                                  ▼
                            ┌─────────┐
                            │ RUNNING │
                            └─────────┘
```

**转换触发条件**：

| 转换 | 触发条件 |
|------|---------|
| PENDING → RUNNING | MainAgent 派发 `TASK_REQUEST` |
| RUNNING → COMPLETED | 任务正常完成，返回 `TASK_RESULT(success)` |
| RUNNING → FAILED | 任务不可恢复失败（L3 执行失败超最大重试、IA 永久性错误） |
| RUNNING → INTERRUPTING | 收到 INTERRUPT（CANCEL / OVERRIDE / PAUSE / TIMEOUT） |
| INTERRUPTING → CANCELLED | CANCEL 级联完成，子 Agent 全部返回 INTERRUPT_ACK |
| INTERRUPTING → PAUSED | PAUSE 级联完成，SAVE_PARTIAL 收集完毕，`paused_reason` 写入状态文件 |
| INTERRUPTING → RUNNING | OVERRIDE(`amendable=true`)：PlanAgent 复用，接收修正后的 TASK_REQUEST |
| CANCELLED + amendable=false | MainAgent spawn 新 PlanAgent 替代 |
| PAUSED → RUNNING | RESUME 消息 → MainAgent 加载 state_snapshot → 派发 TASK_REQUEST（含快照） |
| PAUSED (attempt_exhausted) → RUNNING | RESUME 时重置 `attempt_count=0`，重新向用户提问 |

**并发说明**：
- 会话内可同时有多个 `RUNNING` 的 PlanAgent（受 §7 并发度限制）
- 子 Agent 共享父 PlanAgent 的 `TaskStatus`（与父同步结束，不独立跟踪）
- `INTERRUPTING` 是瞬态：级联完成后立即转入目标终态（CANCELLED / PAUSED）

### 10.3 pending_confirms 生命周期

`pending_confirms` 在 MainAgent 上维护，管理三类确认来源：

| 来源 | 触发 | 确认类型 | 超时行为 |
|------|------|---------|---------|
| `cancel_rule` | CANCEL cascade 中 `regret_level` 达到确认门槛 | `accept` / `reject` | 超时 → 按 `cancel_rule` 默认行为（`accept`=执行取消，`reject`=放弃） |
| `l3` | L3 执行请求返回 `confirm_required`（HITL） | `accept` / `reject` | 超时 → 自动 `reject`（拒绝执行） |
| `planagent` | PlanAgent 发送 `CLARIFY_REQ` | `answer` | 超时 → MainAgent 发送 `CLARIFY_RESP(timeout)`，PlanAgent 决定行为 |

**生命周期**：
```
pending_confirms 新增项
       │
       ▼
WAITING_CONFIRM 激活
       │
       ├── 用户 CONFIRM 回复 → 匹配 seq → accept/reject/answer → 移除该项
       │                                                           │
       │                                                    窗口为空？
       │                                                           │
       │                                                    退出 WAITING_CONFIRM
       │
       ├── attempt_count 耗尽 → 关联任务 INTERRUPT(SAVE_PARTIAL) → PAUSED
       │
       └── expires_at 超时 → auto-reject → 移除该项 → (同上)
```

---

## 11. 交叉引用

- **L1 消息入队**：[L1-多渠道接入网关.md](./L1-多渠道接入网关.md)
- **L3 执行接口**：[L3-安全执行引擎.md](./L3-安全执行引擎.md)
- **L4 记忆读写**：[L4-记忆管理.md](./L4-记忆管理.md)
- **L5 定时任务注入**：[L5-定时任务调度.md](./L5-定时任务调度.md)
- **L6 配置驱动**：[L6-配置中心.md](./L6-配置中心.md)
- **IA 完整提示词**：[details/prompts/IA系统提示词.md](../详细设计/prompts/IA系统提示词.md)（约 3000 tokens，含 9 步决策树、12 示例、低置信度协议）

---

## 12. 修正记录

| 日期 | 依据 | 变更内容 |
|------|------|---------|
| 2026-05-22 | verified-issues-sorted.md P1-2, P2-1, P2-3, P2-4, P2-5, P2-6, P2-7, P2-8 | 1. §3.2 标题 "7+1 → 8+1" → "9 大模块"（P2-8）<br>2. 新增 §9 Skills 注册表：`SkillDef` 数据类、`SkillRegistry` 接口、PlanAgent 启动注入流程（P1-2）<br>3. 新增 §2.0 L2→L1 回复构造流程：MainAgent 从 IA 输出构造 MessageContent + Target → L1.send_message()（P2-1）<br>4. 新增 §5.3.1 Agent 销毁标准流程：status→L3.release→L0.unregister→workspace 归档（P2-3）<br>5. §6.6 错误传播引用修正：L5 → L3 §4.4 + 自引 §6.1（P2-4）<br>6. §6.3 RESUME 管道后新增 attempt_exhausted RESUME 行为：重置 attempt_count，重新提问（P2-5）<br>7. 新增 §5.4 session.mode 对 MainAgent 实例化与行为的影响表（shared vs per_user）（P2-6）<br>8. L3 超时级联行为引用 L3 §4.4（P2-7） |
| 2026-05-22 | verified-issues-sorted.md P1-6; TODO-STATEMACHINE (L2) | 1. 新增 §8 TaskType 枚举：TaskType(str, Enum) 定义（7 种类型，匹配 L6 task_regret_defaults 键）；IA 输出可选 `task_type` 字段；regret_level 查找流程；L6 契约（P1-6）<br>2. 新增 §10 L2 状态机形式化：会话级状态机（6 状态 + ASCII 图 + 约束）；任务级状态机（TaskStatus 8 转换 + ASCII 图 + 触发条件表）；pending_confirms 生命周期（3 来源 + 超时行为）<br>3. §9→§11 章节编号 +1（因插入 §8），§10→§12 |
| 2026-05-22 | design-review-after-fix.md B2/R7/R8/O1/O2/O9/I2 | 1. §2.1 状态机从 4 状态同步为 6 状态：更新标题、ASCII 图、`session_state` 字段类型（B2/S1/S2/S4）<br>2. PendingConfirm 三个字段从裸 `str` 改为枚举：`ConfirmType`/`ConfirmSource`/`ConfirmStatus`（R7）<br>3. PausedTask.agent_type 从 `str` 改为 `AgentType` 枚举（R7）<br>4. `WAITING_INTERRUPT` → `INTERRUPTING` 统一（R8/S3）<br>5. §3.2 `IAContext.session_id` → `session_key`（O2/I7）<br>6. §5.4 shared 模式 SessionKey 补全为 6 字段（O1/I2）<br>7. TaskStatus 枚举添加与 L5 同名状态区分说明（O9） |

