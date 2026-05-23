# AGENTS.md — Sora Assistant

## What this is

This is an **architecture/design-phase** repository for a seven-layer personal assistant system (analogous to OpenClaw). There is **no source code yet** — only design documents in Chinese. The project is in the architectural design stage.

## Project state

- **Phase**: Architecture design (pre-implementation)
- **Language target**: Python (`asyncio`)
- **Deployment**: Single-process initially, multi-process architecture ready; `asyncio` concurrency model; `UDS + JSON frames` for cross-process IPC (not gRPC)
- **No source code** — no package.json, Makefile, Dockerfile, CI, tests, or any source files
- **Design discussions**: `docs/history/` — historical conversation transcripts and raw design records
- **Design analysis tools**: `docs/analysis/` — ralph prompt scripts (v2.0, auto-archiving) + versioned analysis products
- **Authoritative design docs**: `docs/design/` — 概要设计 (high-level architecture) + 详细设计 (implementation specs)
- **Historical archive**: `docs/history/` — timestamped snapshots of design discussions, research notes, and superseded docs
- **Status tracking**: [`docs/design/概要设计/状态追踪.md`](docs/design/概要设计/状态追踪.md) — living checklist
- **Design principles**: [`docs/design/设计原则.md`](docs/design/设计原则.md) — 16 core principles at design root

## Source-of-truth documents

### Authoritative (docs/design/)

| File | Content |
|---|---|
| [`概要设计/架构总设计.md`](docs/design/概要设计/架构总设计.md) | **Highest-authority architecture summary.** Seven-layer architecture total diagram, data flow, key decision table, agent communication protocol. |
| [`概要设计/L0-基础服务.md`](docs/design/概要设计/L0-基础服务.md) | ✅ Created — L0Registry interface, three mapping tables, IPC, persistence + TODO-L0 |
| [`概要设计/L1-多渠道接入网关.md`](docs/design/概要设计/L1-多渠道接入网关.md) | BaseAdapter interface, StandardMessage, SessionKey model (6-field), Telegram/Discord adapters |
| [`概要设计/L2-Agent编排中枢.md`](docs/design/概要设计/L2-Agent编排中枢.md) | MainAgent structure, IA intent analysis, 9 message relation types, TaskStatus, PAUSE/RESUME, session state machine, interrupt handling |
| [`概要设计/L3-安全执行引擎.md`](docs/design/概要设计/L3-安全执行引擎.md) | Three backends (MCP/Shell/Python), L2↔L3 protocol, 11 built-in tools, L0 query for workspace routing, HITL confirmation |
| [`概要设计/L4-记忆管理.md`](docs/design/概要设计/L4-记忆管理.md) | MemoryService interface, Key model (M0–M3), short-term/long-term/RAG, Dreaming pipeline |
| [`概要设计/L5-定时任务调度.md`](docs/design/概要设计/L5-定时任务调度.md) | Cron → L0 query → message queue injection, fan-out protection |
| [`概要设计/L6-配置中心.md`](docs/design/概要设计/L6-配置中心.md) | YAML schema, bot-level role_id, skills config, task_regret_defaults, sharing rules |
| [`概要设计/关于session_key的模型.md`](docs/design/概要设计/关于session_key的模型.md) | **Final specification** for SessionKey (6-field), L0 registry, workspace model, memory adjustments |
| [`详细设计/prompts/IA系统提示词.md`](docs/design/详细设计/prompts/IA系统提示词.md) | IA system prompt (~3000 tokens, 9-step decision tree, 12 examples) |
| [`概要设计/ambiguities.md`](docs/design/概要设计/ambiguities.md) | Design ambiguities with answers — all resolved |
| [`概要设计/状态追踪.md`](docs/design/概要设计/状态追踪.md) | Living checklist: 17/17 items synced ✅ |
| [`设计原则.md`](docs/design/设计原则.md) | **16 core design principles** — cross-reference matrix, tension analysis, at design root |

### Historical (docs/history/)

| File | Content |
|---|---|
| `2026-05-15-v1/架构设计记录-历史文件.md` | Full conversation transcript — read for design rationale |
| `2026-05-17-v1/research-opencode-openclaw-l3.md` | Research: OpenCode/OpenClaw patterns for L2↔L3 |
| `2026-05-19-v1/架构设计.md` | Original compiled design doc (superseded by docs/design/ for current state) |
| `2026-05-19-v1/架构设计-讨论状态.md` | Session-state snapshot — historical reference |
| `2026-05-19-v1/handoff-l2l3-boundary.md` | Handoff: L2↔L3 boundary design summary |
| `2026-05-21-v1/项目想法.md` | Original project ideas and brainstorming |

### Analysis archive (docs/analysis/)

| File | Content |
|---|---|
| `ralph-prompt-core.md` | Core analysis prompt (v2.0, auto-archives to versioned subdirs) |
| `ralph-prompt-fix.md` | Fix prompt (v2.0, reads from latest analysis) |
| `latest.txt` | Text pointer to latest analysis subdirectory |
| `{date}-v{N}/ralph-findings.md` | Analysis findings reports (per-run) |
| `{date}-v{N}/analysis-state.json` | Analysis state tracking (per-run) |

**Ralph Loop 使用方式**：

```bash
# 设计扫描（core）：找出矛盾、模糊、遗漏
"$(cat docs/analysis/ralph-prompt-core.md)" --max-iterations 15 --completion-promise "ANALYSIS_COMPLETE"

# 设计修复（fix）：逐条修正发现的问题
"$(cat docs/analysis/ralph-prompt-fix.md)" --max-iterations 15 --completion-promise "FIX_COMPLETE"
```

每次运行自动在 `docs/analysis/{YYYY-MM-DD}-v{N}/` 创建版本化子目录，产物（`ralph-findings.md`、`analysis-state.json`）写入该目录，运行结束后更新 `latest.txt`。

## Seven-layer architecture (finalized)

```
第 0 层  基础服务（L0）     全局关系注册中心 — agent→session 映射、agent 父子关系、活跃会话列表
第 1 层  多渠道接入网关      Telegram/Discord adapters, message normalization, SessionKey construction
第 2 层  Agent 编排中枢      Message routing → session state machine → task scheduling → agent runtime
第 3 层  安全执行引擎        MCP/Shell/Python sandbox execution, HITL confirmation, workspace enforcement
第 4 层  记忆管理            Short-term / long-term / RAG / Dreaming, cross-cuts ALL layers
第 5 层  定时任务调度        Cron → L0 query active sessions → virtual events → message queue
第 6 层  配置中心            YAML + env vars, injected into all layers at startup
```

**L0** is the foundational service layer — agent relationship registry (parent_map, agent_session_map), supporting both single-process direct calls and multi-process UDS+JSON IPC. L3 and L5 query L0 for session/workspace routing.

**L4 is a cross-cutting concern** — all layers can call it. L2 is the primary consumer (read/write working memory). L3 writes audit logs. L5 triggers Dreaming/Compact.

## Key finalized design decisions

| Decision | Conclusion |
|---|---|
| Session identifier | **SessionKey** (6 fields): adapter_name, room_id, sub_room, user_id, role_id, type |
| L0 foundation layer | Global registry: `agent_id → parent_agent_id`, `agent_id → SessionKey`. Singleton + async. Single-process memory, multi-process UDS+JSON |
| L2 threading model | Multi-agent runtime: **MainAgent** (per-session, zero LLM, lazy-loaded) delegates to dynamic sub-agents |
| Agent lifecycle | **Lazy session**: MainAgent created on first message, suspended to disk on idle timeout. PlanAgent/子Agent spawned on demand, depth limit v1=1 |
| Agent communication | **Chain delegation** (TaskRequest/TaskResult) + **limited event bus** (discovery/sys topics only) |
| Agent registration | L2 spawns agent → calls `L0.register_agent(agent_id, parent_id, session_key)`. L3 queries L0, never maintains its own mapping |
| Memory write authority | **Only MainAgent** writes to L4 user memory; sub-agents are read-only |
| Memory key model | Short-term: full `SessionKey` (6-field). Long-term: `(role_id, canonical_user_id)`. MemoryFragment includes `author_id`. Internal memory layers renamed **M0/M1/M2/M3** |
| Confirmation state ownership | L2 session state machine owns it; L3 executes only, never participates in dialog |
| Message backlog | Message queue + per-session partitioned consumption (natural concurrency, in-order) |
| L1/L2 boundary | L1 = adapter + send/receive only, zero business logic. L1 constructs SessionKey, routes to MainAgent. **Queue mode** (not callback) |
| L1 → L2 interface | Queue mode. L1 pushes StandardMessage to queue; queue routes by session_key to correct L2 process |
| L5 session routing | L5 calls `L0.list_active_sessions()` → constructs virtual messages → injects into message queue (queue handles process routing) |
| WeChat/QQ adapters | v1 NOT implemented. Architecture placeholder only, no extension points reserved |
| Agent depth limit | v1 = 1 (PlanAgent → 子Agent, 子Agent cannot spawn further). Tree depth >1 deferred |
| Workspace isolation | Same-session: path hierarchy auto-determination (writable by owning PlanAgent, read-only for others). Cross-session: L6 `sharing.access_rules` explicit declaration |
| Workspace structure | `{root}/{session_key}/runtimes/plans/{plan_agent_id}/` — writable; finished → read-only; uploads/ — shared read-only |
| L3 execution flow | Query L0 for root_plan_agent_id + session_key → compute workspace path → path-based permission check → execute |
| Skills/Tools/Prompts ownership | Tool = L3. Skill = L2 (with `tool_refs` referencing L3 Tool names). Prompt = L2. Skills Registry: summary design phase, L6 `skills:` config section |
| Config hot-reload | v1 NONE. All config changes require restart. Rule hot-reload deferred to future version |
| Rule learning pipeline | L5 cron triggers RuleLearner(LLM) → analyzes L4 diff logs → candidate rules → tiered review. v1 no auto-apply; rules require manual deployment |
| MainAgent internal structure | Pure router + state machine (no LLM). IntentAnalyzer (LLM) is a temporary sub-agent (function call, not sub-agent task). Two concurrent coroutines: `_consume_inbound` + `_consume_notifications`. Rules→hints→IA: lightweight rules feed hints into IA context |
| Message relation model | **9 types** (RESUME/CONFIRM/SEQUENTIAL/PAUSE/CANCEL/OVERRIDE/MERGE/ADD_ON/INDEPENDENT) — IA free to decide (prompt-guided). IA output: `reply` + `relationships` |
| Intent disambiguation | IA disambiguation via `reply` directly. pending_confirms manages cancel_rule/l3/planagent confirmations only |
| Interrupt handling | Relationship-driven. OVERRIDE→interrupt+spawn. CANCEL→confirm→cascade. Non-user interrupts (timeout/crash) use same cascade |
| CANCEL confirmation | Multi-tier: `has_side_effects` (hard gate) + `regret_level` (soft gate, L6 preset + PlanAgent raise) + user prefs |

## Agent communication protocol

### Message types

| Type | Direction | Purpose |
|---|---|---|
| `TASK_REQUEST` | parent → child | Delegate subtask (with context snapshot) |
| `TASK_RESULT` | child → parent | Return result (success/failure/partial) |
| `PROGRESS` | child → parent | Intermediate status report |
| `CLARIFY_REQ` | child → parent | Request more info (or confirm from user) |
| `CLARIFY_RESP` | parent → child | Reply to sub-agent's question |
| `INTERRUPT` | parent → child | Cancel current task |
| `INTERRUPT_ACK` | child → parent | Stopped, returning progress |
| `DISCOVERY_EVENT` | any → bus | Discovery sharing (non-blocking, droppable) |
| `SYS_EVENT` | scheduler → bus | System control events (interrupt/reconnect) |

### Event bus scope (limited)

- Only two topics: `discovery.{session_key.to_key()}` and `sys.{session_key.to_key()}`
- Only MainAgent and PlanAgent subscribe
- Publish-and-forget, messages are droppable

## Session state machine

```
User message:        IDLE → _drain_inbound() → WAITING_ANALYSIS → IA result (reply + relationships)
Sub-agent done:      WAITING_SUBTASK → (notify_queue) → spawn next or compose response
Confirm/clarify:     pending_confirms sliding window (cancel_rule/l3/planagent only) → CONFIRM relation → _confirm_router
Interrupt:           WAITING_* → INTERRUPT → WAITING_INTERRUPT → (ACK) → IDLE or new task
Idle timeout:        IDLE/WAITING_* → timeout → suspend to disk
```

## Agent state file structure

```
~/.assistant/states/{session_key.to_path()}/
├── main.json           ← MainAgent state
├── main.pending        ← queued user messages
├── t1_plan.json        ← sub-agent states
├── t1_1_search.json
└── ...
```

**Write triggers**: `pending_confirms` 有新增或移除时, `WAITING_SUBTASK`, suspend, cleanup. NOT written on transient events (message received, sub-result returned).

## L0 Registry interface (defined)

```python
class L0Registry:
    async def register_agent(agent_id: str, parent_agent_id: str | None, session_key: SessionKey) -> None
    async def unregister_agent(agent_id: str) -> None
    async def get_parent(agent_id: str) -> str | None
    async def get_session_key(agent_id: str) -> SessionKey | None
    async def get_root_plan_agent(agent_id: str) -> str | None
    async def list_active_sessions() -> list[SessionKey]
```

Single-process: direct memory. Multi-process: UDS + JSON frames (same as L3/L4 IPC).

## SessionKey model (defined)

```python
@dataclass(frozen=True)
class SessionKey:
    adapter_name: str                          # "telegram", "discord"
    room_id: str                               # 私聊: user_id, 群聊: chat_id/guild_id
    sub_room: str | None                       # Telegram topic_id, Discord channel_id
    user_id: str | None                        # 私聊有值, 群聊 None
    role_id: str                               # L6 bot role, e.g. "work_assistant"
    type: Literal["direct", "group", "topic", "channel"]
```

L6 `adapters.<platform>.bots[].role_id` → L1 Adapter constructs SessionKey → routes to MainAgent → L4 uses SessionKey as memory partition key.

## L4 MemoryService interface (defined)

```python
class MemoryService(ABC):
    async def save_short_term(self, session_key: SessionKey, fragments: list[MemoryFragment]) -> None
    async def get_working_memory(self, session_key: SessionKey, limit: int = 50) -> list[MemoryFragment]
    async def search_long_term(self, query: str, session_key: SessionKey, top_k: int = 5) -> list[MemoryFragment]
    async def write_audit_log(self, entry) -> None
    async def get_dream_context(self, session_key: SessionKey, query_hint: str | None = None) -> DreamContext
```

`MemoryFragment` includes `author_id: str` for group chat speaker identification.

Single-process mode: pass `L4Service` instance directly. Multi-process: `UDSConnection` wrapper, same interface signature.

## Message relation model (for IntentAnalyzer)

### Nine semantic relationship types

| Relationship | Definition | Interrupts? | Example |
|---|---|---|---|
| `RESUME` | Restore paused task from state_snapshot | — | "继续查航班" |
| `CONFIRM` | Answer pending confirmation/clarification (accept/reject/answer) | No | "确认" → accept cancel; "17号" → answer clarify |
| `SEQUENTIAL` | New task requiring prior task's output | No (queued after) | "订酒店" depends on flight arrival |
| `PAUSE` | Suspend task, retain partial state for later resume | **Yes** | "等一下" → SAVE_PARTIAL → PAUSED |
| `CANCEL` | Terminate task, no replacement intent | **Yes** | "算了不去了" |
| `OVERRIDE` | Replace/modify existing intent | **Yes** | "改成北京" replaces "上海" |
| `MERGE` | Refine same intent (add params/constraints) | No | "查航班" + "早班的" |
| `ADD_ON` | New task, same scene, no output dependency | No (can parallelize) | "查天气" alongside 查航班 |
| `INDEPENDENT` | Unrelated to all active tasks | No (can parallelize) | "今天天气怎么样" |

**amendable flag** (OVERRIDE only): `true` = same intent structure, reuse PlanAgent with corrected params. `false` = different intent structure, destroy and spawn new PlanAgent.

### Rules→hints→IA flow

Lightweight rules (CancelMatcher, ConfirmMatcher) no longer decide independently. Their output becomes `hints` in IA context:

```python
IA_context = {
    "hints": {
        "potential_cancel": bool | None,
        "potential_confirm": bool | None,
        "cancel_keywords_matched": List[str],
        "adapter_hints": dict
    }
}
```

IA (LLM, prompt-guided) makes the final decision. MainAgent acts on IA's output per the routing table.

### IA freedom

IA classification is **prompt-guided, not code-enforced**. The decision tree lives in the IA system prompt. MainAgent only validates against the known type enum.

### Intent disambiguation

When IA confidence is low: IA generates a question via `reply` directly → user responds in next message → new IA instance reads `system_last_said` + conversation context → determines if user answered.

pending_confirms items only come from three sources:
- `cancel_rule`: MainAgent needs confirm before cascade CANCEL
- `l3`: L3 execution needs human confirmation
- `planagent`: PlanAgent needs user info via CLARIFY_REQ

For all three, IA outputs `CONFIRM` relation with `ConfirmReply(seq, action)` to match user responses against pending items:
- `action=accept` → execute (e.g., cascade cancel)
- `action=reject` → abandon
- `action=answer` → CLARIFY_RESP back to PlanAgent

## IA context management (designed)

IA is a **stateless** temporary sub-agent. MainAgent builds a complete context snapshot on each invocation:
- **7 modules**: pending messages (≤20), active task summaries (≤5), previous messages (original text), system_last_said, recent turns (≤10, with Dreaming compression), hints (rules + L1 metadata), pending_confirms (unexpired only, 3 sources)
- **No session_state**: active_tasks + pending_confirms provide all system context IA needs.
- **Fact-based, not judgment-based**: IA receives original user messages and system facts — NOT the previous IA's analysis output. Continuity comes from L4 memory + MainAgent state.
- **PROGRESS isolation**: transient progress messages excluded from `recent_turns`
- IA never persists its own state; MainAgent holds all truth (task tree, state, history)
- `causal consistency` managed by MainAgent's task tree, not inferred from chat history

## L1 → L2 message delivery

L1 delivers messages **one at a time** (not batched). L2 MainAgent uses `_drain_inbound()` on `inbound_queue` (asyncio.Queue): waits for at least one message, then immediately drains all accumulated messages before calling IA. This gives natural merging of near-simultaneous messages without artificial delay.

Key: IA processes a batch (not single message). Every message gets a `reply` via IA output. Reply is sent before relation handling.

## Workspace model

```
{workspace_root}/
  sessions/
    {session_key}/
      uploads/                         # User uploads (read-only for all PlanAgents)
      runtimes/
        plans/
          {plan_agent_id}/             # Writable by owning PlanAgent + children
          {plan_agent_id}_finished_ts/ # Archived (read-only)
```

Same-session permissions auto-determined by path. Cross-session/external sharing via L6 `sharing.access_rules`.

## Interrupt handling (relationship-driven, confirmed)

All user-driven interrupts flow through the message relation model:

- **OVERRIDE** → IA outputs override → MainAgent interrupts task tree → cascade → `amendable=true` → reuse PlanAgent; `amendable=false` → destroy + spawn new PlanAgent
- **CANCEL** → IA outputs cancel → MainAgent checks `has_side_effects` → confirms with user if needed → cascade cancel → IDLE

Non-user interrupt sources (timeout, parent cancel, shutdown, crash) use internal signals. Same cascade mechanism, different trigger.

**INTERRUPT payload**: `reason` (OVERRIDE_INTERRUPT/USER_CANCEL/TIMEOUT/PARENT_CANCEL/SHUTDOWN), `scope` (THIS_TASK/CASCADE_ALL/ALL_CONVERSATION), `after_interrupt` (DISCARD/SAVE_PARTIAL/ROLLBACK), `trigger_relation`, `trigger_amendable`, `user_message`, `explanation`.

**SAVE_PARTIAL**: `InterruptAck` is recursive — each agent returns `partial_result` + `children_acks` + `state_snapshot`.

**Interrupt nesting**: `_pending_interrupts` queue. CANCEL > OVERRIDE priority. ACK idempotency via `last_interrupt_id`.

**CANCEL skip confirmation**: Multi-tier check — `has_side_effects` (hard gate, L3-tagged) + `regret_level` (soft gate, L6 preset + PlanAgent raise). Core rule: side-effectful actions must confirm. `quick_cancel_mode` pref can skip soft-gate confirmations.

## Rule learning pipeline

L5 cron triggers `RuleLearner` (LLM). Analyzes L4 diff logs (rule-vs-IA mismatches). Generates `RuleSuggestion` (add/remove keywords and negative patterns with confidence). Tiered application: confirm_patterns auto-apply; cancel_keywords need manual review. **v1: no hot-reload; rules require manual deployment + restart.**

## Pending design areas

| Area | Status |
|---|---|
| L3 built-in tool modularization | ⏳ 11 tools identified; interface signatures pending; implementation details deferred to detail design |
| L0 formal design doc (`L0-基础服务.md`) | ✅ Created — L0Registry interface, tree structure, IPC, persistence + TODO-L0 |
| IA system prompt as standalone doc | ✅ Created — `docs/design/详细设计/prompts/IA系统提示词.md` (9-step decision tree, 13 examples) |
| `regret_level` source & semantics (§8) | ✅ Resolved — L6 config preset + PlanAgent raise; hard/soft gate model |
| PAUSE / RESUME operations (§10.3/10.4) | ✅ Resolved — 9 IA relations, TaskStatus enum, task-level state, session non-blocking |
| L6 `skills:` config section detail | ⬜ Strategy confirmed; schema detail pending (deferred to detail design) |
| All design docs synced to final decisions | ✅ See [`docs/design/概要设计/状态追踪.md`](docs/design/概要设计/状态追踪.md) — 31/31 issues resolved, 16/16 design principles validated |
| TODO-STATEMACHINE | ✅ Completed (2026-05-22) — L2 (session + task), L3 (execution), L1 (connection), L5 (scheduler) state machines formalized |
| Design principles doc | ✅ Created — [`docs/design/设计原则.md`](docs/design/设计原则.md) — 16 core principles, cross-reference matrix, tension analysis |
| Ralph Loop analysis (Round 1 + Round 2) | ✅ Completed (2026-05-23) — 31 issues found and resolved across 12 documents; exit condition met |

## Working with this repo

- **Design changes**: Update `docs/design/概要设计/` for architecture; `docs/design/详细设计/` for implementation details. Update `docs/history/` with timestamped snapshots when major design changes occur. Update `AGENTS.md` to reflect major new decisions.
- **Status tracking**: Update [`docs/design/概要设计/状态追踪.md`](docs/design/概要设计/状态追踪.md) whenever a decision is made or a document is updated.
- **Starting implementation**: When coding begins, this AGENTS.md should be updated with actual code conventions, build commands, and project tooling.
- **Design analysis**: Run Ralph Loop via `"$(cat docs/analysis/ralph-prompt-core.md)" --max-iterations 15 --completion-promise "ANALYSIS_COMPLETE"`. Each run auto-archives to `docs/analysis/{YYYY-MM-DD}-v{N}/`.
- **Language**: All design docs are in Chinese. Key variable/API names in code should use English (per design doc examples).
- **No build system, no tests, no linting config exists yet** — these will be created at implementation time.
