# Ralph Findings — 设计分析发现报告

> **生成日期**：2026-05-22
> **分析方法**：逐文档精读 + 跨文档交叉验证 + 边界条件推演
> **基准文档**：`docs/design/` 下全部权威设计文档
> **历史参考**：`docs/history/verified-issues-sorted.md`（35 项已修正）、`docs/history/design-review-after-fix.md`

---

## 分析范围与方法

本次分析覆盖以下文档的逐行交叉验证：

| 文档 | 行数 |
|------|------|
| 架构总设计.md | 468 |
| L0-基础服务.md | 468 |
| L1-多渠道接入网关.md | 323 |
| L2-Agent编排中枢.md | 785 |
| L3-安全执行引擎.md | 534 |
| L4-记忆管理.md | 316 |
| L5-定时任务调度.md | 306 |
| L6-配置中心.md | 342 |
| 关于session_key的模型.md | 409 |
| IA系统提示词.md | 324 |
| ambiguities.md | 382 |
| 状态追踪.md | 156 |

---

## 已验证历史问题状态

历史报告（verified-issues-sorted.md）中的 35 项问题，经 design-review-after-fix.md 确认已全部修正。本次分析基于修正后的最新文档版本，不重复已修正问题。

---

## 新发现的问题

### 类别 A：矛盾（Contradiction）

#### A-1：M0 存储上限与 Dreaming 触发阈值不一致
- **严重等级**：P2（中等）
- **涉及文档**：
  - `L4-记忆管理.md` §4 M0："最近 N ≤ 10 轮完整对话"
  - `L4-记忆管理.md` §5.3 触发策略："内存压力 short_term > 20 轮 → Stage 1"
- **问题描述**：M0 定义存储 ≤10 轮，但 Dreaming Stage 1 触发条件是 >20 轮。若 M0 上限为 10，则永远不可能达到 20 轮触发阈值，Stage 1 内存压力触发条件形同虚设。两处数字必须对齐。
- **建议修正**：统一为同一数字（建议 M0 上限 = 20 轮，Stage 1 触发 = >20 轮），或明确 M0 "≤10 轮"指完整 IA 轮次（每轮含用户+助手消息，即 ≤20 条原始消息），而触发阈值 "20 轮" 指消息条数。
- **意见**：M0 的“≤10 轮”与 Dreaming Stage 1 触发条件的“>20 轮”存在单位不一致，导致逻辑矛盾。
  建议统一以**原始消息条数**为内部计量单位：M0 上限设为 20 条消息（对应 10 个完整 IA 轮次），Stage 1 触发条件设为短消息条数 >20 条（即超过 10 轮）。
  文档中需明确换算关系，避免后续歧义。

---

### 类别 B：模糊 / 未定义行为（Ambiguity）

#### B-1：ConfirmInfo 数据类未定义

- **严重等级**：P1（严重）
- **涉及文档**：`L3-安全执行引擎.md` §3.3 ActionResult：`confirm_info: ConfirmInfo | None = None`
- **问题描述**：`ConfirmInfo` 被引用但全量文档中从未定义。此类型承载 L3 向 L2 传递的确认上下文信息（操作描述、danger_level、确认令牌等），是 HITL 确认流程的核心数据结构。缺失将阻塞 L2→L3 确认回路的详细设计。
- **建议修正**：在 L3 §3 补充 `ConfirmInfo` dataclass 定义，至少包含：`action_description: str`、`danger_level: str`、`confirmation_token: ConfirmationToken`、`affected_paths: list[str]`。

#### B-2：ExecutionAudit 数据类未定义

- **严重等级**：P2（中等）
- **涉及文档**：`L3-安全执行引擎.md` §3.3 ActionResult：`execution_audit: ExecutionAudit | None = None`
- **问题描述**：`ExecutionAudit` 被引用但未定义。此类型承载执行审计信息，用于 L4.write_audit_log() 的入参转换。
- **建议修正**：在 L3 §3 定义 `ExecutionAudit` dataclass，包含：`agent_id`、`session_key`、`tool_name`、`backend`、`exit_code`、`duration_ms`、`timestamp`、`stdout_preview`、`stderr_preview`。

#### B-3：FilePrecondition 数据类未定义
- **严重等级**：P2（中等）
- **涉及文档**：`L3-安全执行引擎.md` §3.2 ActionRequest：`preconditions: list[FilePrecondition] | None = None`
- **问题描述**：`FilePrecondition` 是 OCC 一致性保障的核心参数，但未定义。推测包含文件路径和期望的版本号/哈希，但缺乏权威定义。
- **建议修正**：在 L3 §3 定义 `FilePrecondition` dataclass，至少包含：`path: str`、`expected_version: int | None`、`expected_hash: str | None`。

#### B-4：用户偏好存储位置未定义
- **严重等级**：P1（严重）
- **涉及文档**：`L2-Agent编排中枢.md` §6.4：`user_prefs.quick_cancel_mode`
- **问题描述**：CANCEL 确认双层检查引用了 `user_prefs.quick_cancel_mode`，但用户偏好的存储位置完全未定义。L6 配置中心无用户偏好段，L4 记忆类型列表中无 "user_preferences" 类型。`user_prefs` 的来源、默认值、持久化策略均为空白。
- **建议修正**：确定存储位置（推荐 L4 长期记忆 M2，type="user_preference"），定义默认值（`quick_cancel_mode: false`），补充 L6 配置覆盖支持（`defaults.user_quick_cancel_mode: false`）。

#### B-5：trace_id 传播机制未定义
- **严重等级**：P1（严重）
- **涉及文档**：
  - `架构总设计.md` §6.1 日志规范：`trace_id` 为必填核心字段
  - `L1-多渠道接入网关.md` §4 StandardMessage：无 trace_id 字段
  - `架构总设计.md` §4.3 AgentMessage：无 trace_id 字段
  - `L3-安全执行引擎.md` §3.2 ActionRequest：无 trace_id 字段
- **问题描述**：日志规范要求跨层共享 `trace_id`，但没有任何数据结构承载该字段。trace_id 无法从 L1 传播到 L2→L3→L4。日志规范形同虚设。
- **建议修正**：在 StandardMessage 新增 `trace_id: str`（L1 生成 UUID），IAContext 传播该值，AgentMessage 和 ActionRequest 携带该值，各层日志从上下文提取。

#### B-6：SendResult 返回类型未定义
- **严重等级**：P2（中等）
- **涉及文档**：`L1-多渠道接入网关.md` §3 BaseAdapter：`send_message() → SendResult`
- **问题描述**：`SendResult` 被引用但从未定义。L2→L1 回复流程（L2 §2.0）依赖此返回值判断发送是否成功。
- **建议修正**：在 L1 §3 定义 `SendResult` dataclass，至少包含：`success: bool`、`message_id: str | None`、`error: str | None`。

#### B-7：ScheduledTaskTrigger 数据类未定义
- **严重等级**：P2（中等）
- **涉及文档**：`L5-定时任务调度.md` §4：`trigger = ScheduledTaskTrigger(...)`
- **问题描述**：`ScheduledTaskTrigger` 被实例化并调用 `to_standard_message()`，但数据类本身未定义。如何映射到 StandardMessage 的各字段（特别是 `source="scheduled"` 和 `text`）不清楚。
- **建议修正**：在 L5 §4 定义 `ScheduledTaskTrigger` dataclass 及 `to_standard_message()` 方法的映射规则。

#### B-8：IA 上下文中多个引用类型未定义
- **严重等级**：P2（中等）
- **涉及文档**：`L2-Agent编排中枢.md` §3.2 IAContext
- **问题描述**：IA 上下文数据类引用了多个未定义的类型：
  - `UserMessage` — pending_messages 和 previous_messages 使用
  - `TaskSummary` — active_tasks 使用
  - `PausedTaskSummary` — paused_tasks 使用
  - `Turn` — recent_turns 使用
  推测这些是 StandardMessage / Task / PausedTask 的精简视图，但缺乏权威定义。这些类型直接影响 IA 提示词的输入构造。
- **建议修正**：在 L2 §3.2 补充这四个 dataclass 的定义（至少列出字段名和类型），或明确标注为对应完整类型的精简别名。

#### B-9：AuditEntry 数据类未定义
- **严重等级**：P2（中等）
- **涉及文档**：`L4-记忆管理.md` §2：`write_audit_log(self, entry: AuditEntry) -> None`
- **问题描述**：`AuditEntry` 是 L3 审计日志写入的核心入参，但未定义。L3 AuditLogger 需要构造此对象，但不知应包含哪些字段。
- **建议修正**：在 L4 §2 定义 `AuditEntry` dataclass，至少包含：`timestamp`、`layer`、`agent_id`、`session_key`、`action_type`、`tool_name`、`target_path`、`outcome`（success/failure/denied）、`detail`。

#### B-10：EntityMention 数据类未定义
- **严重等级**：P3（低）
- **涉及文档**：`L4-记忆管理.md` §8 DreamSummary：`entities: list[EntityMention]`
- **问题描述**：`EntityMention` 被 DreamSummary 引用但未定义。推测包含实体名称、类型、偏移量等，但缺乏权威定义。
- **建议修正**：在 L4 §8 定义 `EntityMention`，至少包含 `name: str`、`entity_type: str`、`confidence: float`。或标注为详设阶段细化。

---

### 类别 C：遗漏 / 缺失设计（Omission）

#### C-1：L6 配置加载流程遗漏 L0 注入
- **严重等级**：P1（严重）
- **涉及文档**：
  - `L6-配置中心.md` §5 配置加载流程：注入 L1→L2→L3→L4→L5，无 L0
  - `L0-基础服务.md` §3 `register_agent()` 需要 `workspace_root: PurePosixPath` 参数（来自 L6）
- **问题描述**：L0 需要 L6 提供的 `workspace_root` 配置才能计算 workspace_path，但 L6 的注入流程完全遗漏了 L0。L0 是基础服务层，应首先注入。
- **建议修正**：L6 §5 配置加载流程第一步增加 `→ 注入 L0 Registry（workspace_root）`，确保 L0 在其他层之前完成配置。

#### C-2：深度限制执行机制不明确
- **严重等级**：P1（严重）
- **涉及文档**：
  - `L2-Agent编排中枢.md` §10.2 TaskStatus：v1 深度 = 1
  - `L0-基础服务.md` §3.1：PlanAgent 直接调用 `L0.register_agent()` spawn 子 Agent
  - `架构总设计.md` §5.3 `L2_DEPTH_EXCEEDED` 错误码
- **问题描述**：PlanAgent 直接调用 L0.register_agent() spawn 子 Agent，但深度限制的执行方不明确。L0 知道树的深度，错误码在 L2ErrorCode 而非 L0ErrorCode 中。如果 PlanAgent 直接调 L0，L2 无法拦截超深 spawn 请求。设计文档未明确：(a) L0 是否在 register_agent 内部检查深度并拒绝？(b) 还是 PlanAgent 必须通过 MainAgent 间接触发 spawn（由 MainAgent 执行深度检查）？
- **建议修正**：明确深度限制的执行方。推荐方案：L0.register_agent() 内部检查深度（因为 L0 持有完整树结构），超出限制时返回 `L0_REG_DEPTH_EXCEEDED`（新增错误码）或统一为 `STATUS_TRANSITION_DENIED`。

#### C-3：PlanAgent 子 Agent 生命周期管理未充分规格化
- **严重等级**：P2（中等）
- **涉及文档**：`L2-Agent编排中枢.md` §5.2 PlanAgent 内部循环
- **问题描述**：PlanAgent 的内部循环代码（§5.2）展示了 `spawn(sub_agent, task)` 和 `await child.result`，但 `spawn()` 的具体机制未定义。关键问题：(a) spawn 是 PlanAgent 的方法还是需要请求 MainAgent？(b) 子 Agent 的 L0 注册由谁负责？(c) 子 Agent 的 interrupt 是 PlanAgent 直接发还是通过 MainAgent 路由？(d) 子 Agent 的 TASK_RESULT 是直接回 PlanAgent 还是经 MainAgent 中转？
- **建议修正**：补充 PlanAgent spawn 子 Agent 的完整流程：spawn() → L0.register_agent() → 创建 Agent 实例 → TASK_REQUEST → 等待 TASK_RESULT → L0.unregister_agent()。明确通信是直接（PlanAgent↔子Agent）还是经 MainAgent 中转。

#### C-4：L3 资源锁崩溃恢复策略缺失
- **严重等级**：P2（中等）
- **涉及文档**：
  - `L3-安全执行引擎.md` §7.2："资源锁：文件级 asyncio.Lock"
  - `L3-安全执行引擎.md` §10 状态机：CLEANUP 释放锁
- **问题描述**：L3 的资源锁是 asyncio.Lock（内存态）。如果 L3 进程崩溃，所有锁状态丢失。重启后：(a) 崩溃前持有的锁已不存在，但文件可能处于部分写入状态；(b) 版本号追踪表丢失，后续读操作无法检测到崩溃期间的文件修改。设计未定义崩溃后的锁恢复和版本号重建策略。
- **建议修正**：定义 L3 启动时的版本号重建流程（重新扫描 workspace 中所有文件，基于文件 mtime/content-hash 重建版本表），或标注为 v2 改进项。

#### C-5：L5 target `user:<user_id>` 对 shared 模式会话不可用
- **严重等级**：P2（中等）
- **涉及文档**：
  - `L5-定时任务调度.md` §5 target 格式：`"user:<user_id>"`
  - `L1-多渠道接入网关.md` §5.2：shared 模式 SessionKey 的 `user_id=None`
- **问题描述**：L5 的 `target: "user:alice"` 通过匹配 session_key.user_id 过滤会话。但在 shared 群聊模式下，SessionKey.user_id=None，无法按用户匹配。这意味着在 shared 模式的群聊中，无法为特定用户调度定时任务。此限制未在文档中声明。
- **建议修正**：在 L5 §5 明确声明此限制：`"user:<user_id>"` 仅对 per_user 模式和 direct 会话有效。shared 模式群聊应使用 `session:` 或 `role:` target。或设计基于 L6 identities 映射的增强匹配（查询 canonical_user_id 涉及的所有 session）。

#### C-6：L5 target `session:` 格式与 `to_key()` 分隔符冲突
- **严重等级**：P2（中等）
- **涉及文档**：
  - `L5-定时任务调度.md` §5：`"session:<session_key>"` 使用 `to_key()` 序列化
  - `关于session_key的模型.md` §2.2：`to_key()` 以 `:` 分隔字段
- **问题描述**：L5 target 格式为 `"session:telegram:-100123:_:_:work:group"`。外层 `session:` 前缀与 `to_key()` 内部的 `:` 分隔符相同，解析时无法区分前缀与内容。例如 `session:telegram:...` 中第二个 `:` 是前缀结束还是字段分隔？虽然可以从左侧贪婪匹配 `session:` 前缀，但设计应避免歧义。
- **建议修正**：改用无歧义的分隔格式，如 `session/<to_key()>`（用 `/` 分隔前缀）或 `session[{to_key()}]`。

#### C-7：L1 send_message 失败时的错误传播未定义
- **严重等级**：P2（中等）
- **涉及文档**：`L1-多渠道接入网关.md` §3 BaseAdapter.send_message()
- **问题描述**：当 L1 适配器断开时（DISCONNECTED/RECONNECTING 状态），L2 调用 `send_message()` 应返回错误。但 SendResult 未定义（B-6），错误传播路径未设计：(a) L2 是否重试？(b) 消息是否缓存待适配器恢复后重发？(c) 是否直接丢弃并记录日志？用户可能看到任务执行了但没收到回复。
- **建议修正**：定义 L1 send_message 失败行为：(a) 返回 SendResult(success=False, error="adapter_disconnected")；(b) L2 记录 WARNING 日志；(c) v1 不重试（避免消息乱序风险）；(d) 可选：缓存最后一条消息，适配器恢复后重发。

#### C-8：L6 配置校验失败时的行为未定义
- **严重等级**：P3（低）
- **涉及文档**：`L6-配置中心.md` §5："Schema 校验"
- **问题描述**：L6 配置加载流程包含 "Schema 校验" 步骤，但未定义校验失败时的行为。是否打印错误并退出？是否降级运行？是否进入安全模式？
- **建议修正**：明确 "校验失败 → 打印错误详情到 stderr → 以非零退出码退出进程"。配置错误不可降级。

#### C-9：declare_watch 语义未定义
- **严重等级**：P3（低）
- **涉及文档**：`L3-安全执行引擎.md` §3.2 ActionRequest：`declare_watch: list[str] | None = None`
- **问题描述**：`declare_watch` 字段出现在 ActionRequest 中但未解释。推测用于声明需要监控变化的文件路径列表，但具体语义（监控什么变化？何时检查？与 OCC 读集的关系？）不清楚。
- **建议修正**：补充 `declare_watch` 的语义说明，或标注为 v2 预留字段（v1 不实现）。

---

### 类别 D：边界条件 / 异常路径（Boundary Condition）

#### D-1：PAUSE 期间 pending_confirms 超时处理
- **严重等级**：P2（中等）

- **涉及文档**：
  - `L2-Agent编排中枢.md` §6.2 PAUSE 管道
  - `L2-Agent编排中枢.md` §10.3 pending_confirms 生命周期
  
- **问题描述**：当用户对有 pending_confirm（如 L3 HITL 确认）的任务发送 PAUSE 时，任务被 INTERRUPT(SAVE_PARTIAL) → PAUSED。但此时 pending_confirms 中仍有活跃确认项。这些确认项的超时计时器仍在运行。L3 类型的 pending_confirm 超时后会 "auto-reject"，但任务已经 PAUSED。超时 auto-reject 是否应该：(a) 清理该 confirm 项但不影响 PAUSED 状态？(b) 触发额外的中断？设计未覆盖此场景。

- **建议修正**：明确 PAUSE 操作时 pending_confirms 的处理策略。推荐方案：PAUSE 时将关联的 pending_confirms 一并暂停（冻结超时计时器），RESUME 时恢复计时。或更简单：PAUSE 时自动 reject 所有 L3 类型的 pending_confirms（已暂停的任务不需要 L3 确认）。

- **意见**：PAUSE 时自动 reject 所有 L3 类型的 pending_confirms。

  **决策理由**：

  1. **语义一致**：PAUSE 代表任务主动中断，未决确认应清理，避免过期残留。
  2. **实现简单**：无需冻结计时器、恢复计时或处理延迟确认消息。
  3. **恢复明确**：RESUME 后任务从保存状态重新执行，需要确认时会重新发起 HITL 请求，安全可控。

#### D-2：OVERRIDE amendable=true 与 RESUME 的组合意图

- **严重等级**：P2（中等）
- **涉及文档**：
  - `L2-Agent编排中枢.md` §4 消息关联模型
  - `details/prompts/IA系统提示词.md` 决策树
- **问题描述**：用户对 PAUSED 任务说 "继续查航班去北京"。IA 决策树按优先级检查：第 0 步 RESUME → 第 5 步 OVERRIDE。但此消息同时包含恢复意图（"继续"）和修改意图（"去北京"）。当前决策树是"命中即停止"，所以会先命中 RESUME（因为提到了已暂停任务），忽略目的地修改。然而用户的真实意图是 "RESUME + MERGE/OVERRIDE 参数"。IA 提示词和决策树未覆盖此组合场景。
- **建议修正**：在 IA 决策树的 RESUME 步骤增加子判断：如果用户消息同时包含参数修改，输出 `RESUME` 关系并在 payload 中携带修正参数（如 `parameter_updates`），RESUME 管道加载 state_snapshot 后合并修正参数。

#### D-3：L5 cron 触发与 session SUSPENDED 的竞态
- **严重等级**：P3（低）
- **涉及文档**：
  - `L5-定时任务调度.md` §4：L0.list_active_sessions()
  - `L2-Agent编排中枢.md` §10.1：IDLE → SUSPENDED（空闲超时）
- **问题描述**：L5 cron 触发时查询 L0.list_active_sessions()，而 MainAgent 正在进行 IDLE→SUSPENDED 转换。存在竞态窗口：(a) L5 在 L0 更新状态前查询 → session 被包含 → 虚拟消息注入 → 消息到达已 SUSPENDED 的 MainAgent；(b) L5 在 L0 更新后查询 → session 不被包含 → 正确跳过。场景 (a) 中，消息到达会触发 MainAgent 恢复（SUSPENDED→IDLE），这实际上阻止了挂起。虽然不是错误，但可能导致预期外行为：用户已长时间不活跃，session 即将挂起，但定时任务触发阻止了挂起。
- **建议修正**：标注为已知行为（可接受），或在 L5 fan-out 时增加 "session_idle_threshold" 过滤（排除空闲 > N 分钟的 session）。

#### D-4：L0 宕机时 L2 PlanAgent spawn 失败的降级策略
- **严重等级**：P2（中等）
- **涉及文档**：
  - `L0-基础服务.md` §5.3 降级模式：L3/L5 有明确降级行为，L2 仅 "本地缓存可短期使用"
  - `L2-Agent编排中枢.md` §5 Agent 运行时
- **问题描述**：L0 宕机时，L2 的降级策略最不清晰：(a) 新 PlanAgent spawn 需要 L0.register_agent() → 失败 → 无法创建新任务；(b) 现有 active PlanAgent 的 L3 调用会因 L0 不可达被拒绝；(c) 现有 paused_tasks 的 RESUME 需要 L0 状态校验 → 失败。L2 的 "本地缓存可短期使用" 仅适用于已有 agent 的查询，不适用于新操作。
- **建议修正**：在 L0 §5.3 或 L2 补充 L2 的 L0 宕机降级行为：(a) 新 spawn 失败 → 向用户报告 "系统暂时无法处理新任务，请稍后重试"；(b) 现有任务继续执行（L3 在 L0 恢复前拒绝执行，任务会等待或超时）；(c) 明确恢复后行为。

#### D-5：L4 完全不可用时的 IA 降级
- **严重等级**：P2（中等）
- **涉及文档**：
  - `L4-记忆管理.md` §1：L4 是 "持久化核心"
  - `L2-Agent编排中枢.md` §3.2 IAContext：`recent_turns`、`dream_context` 均来自 L4
  - `架构总设计.md` §5.5 `L4_WRITE_FAILED`："不阻塞主流程"
- **问题描述**：L4 完全不可用时（非单次写入失败，而是服务不可达）：(a) `recent_turns` 为空 → IA 无对话历史；(b) `dream_context` 为 None → IA 按新用户处理；(c) `active_tasks` 和 `paused_tasks` 由 MainAgent 内存维护，不受影响。但 IA 在完全没有历史上下文的情况下可能做出错误的关系判断（如把恢复请求误判为 INDEPENDENT）。文档未定义 L4 完全不可用时的 IA 降级策略。
- **建议修正**：在 L4 或 L2 补充 L4 完全不可用时的 IA 降级行为：(a) IA 上下文中标注 `memory_degraded=True`；(b) IA 提示词增加降级指引："当 memory_degraded=True 时，优先使用 CONFIRM 关系向用户确认意图，而非直接判断"。

---

### 类别 E：跨层依赖 / 接口契约（Cross-Layer）

#### E-1：StandardMessage.user_id 与 SessionKey.user_id 语义差异未显式声明
- **严重等级**：P3（低）
- **涉及文档**：
  - `L1-多渠道接入网关.md` §4 StandardMessage.user_id："发送者 ID"
  - `L1-多渠道接入网关.md` §5 SessionKey.user_id："私聊有值，群聊 None"
- **问题描述**：同一字段名 `user_id` 在 StandardMessage 和 SessionKey 中语义不同。StandardMessage.user_id 始终是消息发送者（永不为 None），SessionKey.user_id 是会话分区键（群聊为 None）。L2 和 L4 开发者容易混淆。例如，在 shared 群聊中，StandardMessage.user_id="alice_123" 但 SessionKey.user_id=None。
- **建议修正**：在 L1 §5 或 L4 §3.1 增加显式说明："StandardMessage.user_id（消息发送者，永不为 None）≠ SessionKey.user_id（会话分区键，群聊为 None）。MemoryFragment.author_id 应取自 StandardMessage.user_id。"

#### E-2：Dreaming Stage 2 事实矛盾检测机制未定义
- **严重等级**：P3（低）
- **涉及文档**：`L4-记忆管理.md` §5.2 Stage 2："对比新旧 fact: 一致→更新；矛盾→覆盖；新颖→插入"
- **问题描述**：Stage 2 的 "矛盾检测" 依赖语义判断（如 "用户偏好靠窗" vs "用户偏好靠走道"），但实现机制未定义。向量相似度可以检测近似重复，但语义矛盾的判断需要 LLM 推理。设计应明确：(a) 是否使用 LLM 做矛盾判断？(b) 矛盾事实的覆盖策略是什么（时间戳最新优先？置信度优先？）(c) ExtractedFact 的 `supersedes/superseded_by` 链如何维护？
- **建议修正**：标注为详设阶段细化，当前概设阶段的 "LLM 推理 + 置信度排序 + 时间戳" 方向性描述可接受。但应在 L4 §5.2 补充一句 "矛盾检测的具体算法（向量相似度阈值 / LLM 判断 / 启发式规则）留待详设阶段确定"。

---

## 统计摘要

| 类别 | P1（严重） | P2（中等） | P3（低） | 合计 |
|------|:---:|:---:|:---:|:---:|
| A. 矛盾 | 0 | 1 | 0 | **1** |
| B. 模糊/未定义 | 3 | 6 | 2 | **11** |
| C. 遗漏/缺失 | 2 | 5 | 2 | **9** |
| D. 边界条件 | 0 | 3 | 1 | **4** |
| E. 跨层依赖 | 0 | 0 | 2 | **2** |
| **合计** | **5** | **15** | **7** | **27** |

---

## 建议优先级

### 必须在详设前解决（P1，共 5 项）

1. **B-1** ConfirmInfo 定义 — HITL 确认回路的核心数据结构
2. **B-4** 用户偏好存储 — CANCEL 确认流程依赖
3. **B-5** trace_id 传播 — 日志规范的基础设施
4. **C-1** L6 注入 L0 — 基础服务层配置缺失
5. **C-2** 深度限制执行方 — Agent 树完整性保障

### 建议在详设前解决（P2，共 13 项）

6. **A-1** M0 上限与 Dreaming 触发阈值对齐
7. **B-2** ExecutionAudit 定义
8. **B-3** FilePrecondition 定义
9. **B-6** SendResult 定义
10. **B-7** ScheduledTaskTrigger 定义
11. **C-3** PlanAgent 子 Agent 生命周期规格化
12. **C-4** L3 资源锁崩溃恢复
13. **C-5** L5 target 对 shared 模式的限制声明
14. **C-6** L5 session target 格式歧义
15. **C-7** L1 send_message 失败传播
16. **D-1** PAUSE 期间 pending_confirms 处理
17. **D-2** RESUME + 参数修改组合意图
18. **D-4** L0 宕机时 L2 降级策略
19. **B-8** IA 上下文引用类型（UserMessage/TaskSummary/PausedTaskSummary/Turn）未定义
20. **B-9** AuditEntry 数据类未定义

### 可在详设中解决（P3，共 7 项）

21. **B-10** EntityMention 定义
22. **C-8** L6 配置校验失败行为
23. **C-9** declare_watch 语义
24. **D-3** L5 cron 与 SUSPENDED 竞态
25. **D-5** L4 完全不可用时 IA 降级
26. **E-1** StandardMessage.user_id vs SessionKey.user_id 差异声明
27. **E-2** Dreaming 矛盾检测机制

---

## 与历史报告的关系

| 历史问题 | 本次状态 |
|----------|---------|
| verified-issues-sorted.md 35 项 | ✅ 全部已修正，无回退 |
| design-review-after-fix.md 2 阻塞 + 8 建议 | ✅ 全部已修正 |
| 本次新发现 | 27 项（5 P1 + 15 P2 + 7 P3） |

本次发现的 27 项问题以 **数据类定义缺失**（B-1/B-2/B-3/B-6/B-7/B-8/B-9/B-10）和 **边界条件未覆盖**（D 系列）为主，性质不同于历史报告的"矛盾和不一致"。这说明文档间的逻辑一致性已经较好，主要差距在接口定义的完整性和异常路径覆盖。

---

## Round 2 验证结果（2026-05-23）

> **验证基准**：2026-05-23 更新的全部设计文档 + 新增 `docs/design/details/principles/设计原则.md`（16 条原则）
> **验证方法**：逐条比对 ralph-findings.md 各项在最新文档中的状态 + 设计原则交叉验证

### 27 项已有问题的修正状态

| ID | 状态 | 验证说明 |
|----|:---:|---------|
| **A-1** | ⚠️ **部分修正** | M0 说明增加了单位转换（10轮=20条），但 `Dreaming 触发条件中的"轮"同样指原始消息条数` 导致触发阈值 `>20 条` 与 M0 上限 `≤20 条` 处于同一数值边界。触发在 21 条时 fire，但 M0 cap 已将其裁剪至 20 条——触发时机与 cap 的相对顺序未定义。详见下方 A-1-bis |
| **B-1** | ✅ | `ConfirmInfo` 已在 L3 §3.3 定义，含全部推荐字段 |
| **B-2** | ✅ | `ExecutionAudit` 已在 L3 §3.4 定义 |
| **B-3** | ✅ | `FilePrecondition` 已在 L3 §3.2 定义 |
| **B-4** | ✅ | `user_prefs` 已在 L4 §4 M2（`get_user_preference`/`set_user_preference`）+ L6 §2.9（`defaults.user_quick_cancel_mode`）+ L2 §6.4（查找顺序链） |
| **B-5** | ✅ | `trace_id` 已添加至 StandardMessage、AgentMessage、ActionRequest；架构总设计 §6.1 补充完整传播链路说明 |
| **B-6** | ✅ | `SendResult` 已在 L1 §3 定义（success, message_id, error, retry_after） |
| **B-7** | ✅ | `ScheduledTaskTrigger` 已在 L5 §4 定义 + `to_standard_message()` 映射规则 |
| **B-8** | ✅ | `UserMessage`、`TaskSummary`、`PausedTaskSummary`、`Turn` 已在 L2 §3.2 定义 |
| **B-9** | ✅ | `AuditEntry` 已在 L4 §2 定义 |
| **B-10** | ✅ | `EntityMention` 已在 L4 §8 定义 |
| **C-1** | ✅ | L6 §5 加载流程第一步已增加 `→ 注入 L0 Registry（workspace_root）` |
| **C-2** | ✅ | L0 §3 `register_agent()` 已补充深度限制检查（SUB 的 parent 必须为 PLAN；超出→`L0_REG_STATUS_TRANSITION_DENIED`） |
| **C-3** | ✅ | L2 §5.2.1 新增 PlanAgent spawn 子 Agent 完整流程（spawn→L0.register→直接 TASK_REQUEST→await result→L0.unregister）；明确直接通信不经 MainAgent 中转 |
| **C-4** | ✅ | L3 §7.2 新增崩溃恢复：启动扫描重建版本表、asyncio.Lock 随重启清除、precondition_failed 检测部分写入 |
| **C-5** | ✅ | L5 §5 新增限制声明：`user:<id>` 仅对 per_user/direct 有效 |
| **C-6** | ✅ | L5 §5 新增 `session/<to_key()>` 等价写法（`/` 分隔前缀） |
| **C-7** | ✅ | L1 §3 新增 SendResult 失败传播策略表（disconnected/timeout/rate_limited 三种场景） |
| **C-8** | ✅ | L6 §5 明确："校验失败 → 打印错误详情到 stderr → 以非零退出码退出进程。配置错误不可降级" |
| **C-9** | ✅ | L3 §3.2 `declare_watch` 标注为 v2 预留字段，v1 不实现 |
| **D-1** | ✅ | L2 §6.2 明确 PAUSE 时自动 reject 所有 L3 类型 pending_confirms；cancel_rule 和 planagent 类型保留 |
| **D-2** | ✅ | L2 §4 IA 决策树 RESUME 步骤增加子判断：`RESUME + parameter_updates` 合并修正参数 |
| **D-3** | ✅ | L5 §4.2 新增竞态说明：标注为已知可接受行为（定时任务自然唤醒 SUSPENDED session），v2 可选过滤 |
| **D-4** | ✅ | L0 §5.3 新增 L2 降级详细行为表（spawn/execute/resume 各场景 + 恢复后行为） |
| **D-5** | ✅ | L4 §7 新增 `memory_degraded=True` 降级策略：IA 优先使用 CONFIRM 确认意图 |
| **E-1** | ✅ | L1 §5.1 新增显式声明：`StandardMessage.user_id`（永不为 None）≠ `SessionKey.user_id`（群聊为 None） |
| **E-2** | ✅ | L4 §5.2 补充矛盾检测算法方向标注（LLM 推理 + 置信度排序 + 时间戳，详设阶段细化） |

### 修正统计

| 状态 | 数量 |
|------|:---:|
| ✅ 完全修正 | 26 |
| ⚠️ 部分修正 | 1（A-1） |
| ❌ 未修正 | 0 |

---

## Round 2 新发现（设计原则交叉验证 + 残余检查）

> **新增审查维度**：`docs/design/details/principles/设计原则.md`（16 条原则，4 分类，交叉矩阵）

### 类别 A：矛盾（Contradiction）— 残余

#### A-1-bis：M0 cap 与 Dreaming Stage 1 触发阈值的边界重合

- **严重等级**：P3（低）
- **涉及文档**：`L4-记忆管理.md` §4 M0 + §5.3 触发策略
- **问题描述**：上次修正（A-1）新增单位说明"Dreaming 触发条件中的'轮'同样指原始消息条数"，导致：M0 上限 = ≤20 条，Stage 1 触发 = >20 条。触发阈值恰好在 cap 边界上（21 条时触发，但 M0 已裁剪至 20 条）。触发时机（先触发再裁剪 vs 先裁剪再触发）未定义。若先裁剪后触发，则 Stage 1 永远不会因"内存压力"触发。
- **建议修正**：将触发阈值改为 >40 条（对应原"20 轮"的本意，每轮 2 条消息），或明确：触发检查在 cap 裁剪**之前**执行（cap 是保存的最终上限，触发是中间检查点）。
- **意见**：触发阈值 >40 条（对应 20 个完整 IA 轮次，每轮 2 条消息）最符合原意且无歧义。L6 `dreaming.trigger.memory_pressure_threshold` 也需同步改为 40。

---

### 类别 B：模糊 / 未定义 — 新增

#### P-F1：IAHints 数据类未正式定义；adapter_hints 裸 dict 违反 P15

- **严重等级**：P3（低）
- **涉及文档**：
  - `L2-Agent编排中枢.md` §3.2 IAContext：`hints: IAHints`
  - `L4-记忆管理.md` §7：`memory_degraded=True`（IAHints 新增字段）
  - `架构总设计.md` §3.2 规则→hints→IA 流
  - `设计原则.md` P15：类型安全与枚举化
- **问题描述**：
  1. `IAHints` 类型在 L2 §3.2 中被引用但未展示完整 dataclass 定义。已知字段分散在多处：`potential_cancel`/`potential_confirm`（AGENTS.md）、`cancel_keywords_matched`（AGENTS.md）、`adapter_hints`（L2 §3.2 dict）、`memory_degraded`（L4 §7）。完整定义缺失。
  2. `adapter_hints: dict` 使用裸 `dict`，违反 P15（"所有涉及类型、状态的字段必须使用 Python Enum，禁止裸 str"）。虽然 adapter_hints 是平台特定的动态元数据，但至少应使用 `TypedDict` 或定义已知 key 的约束集。
- **建议修正**：在 L2 §3.2 补充完整的 `IAHints` dataclass 定义，至少包含 5 个字段及类型注释。`adapter_hints` 保留 `dict` 但添加注释说明其为平台动态元数据（与 `StandardMessage.adapter_hints` 语义一致）。

---

### 类别 C：遗漏 / 缺失 — 新增

#### P-F2：L0 自身无正式状态机（P14 覆盖缺口）

- **严重等级**：P3（低）
- **涉及文档**：`L0-基础服务.md`、`设计原则.md` P14
- **问题描述**：P14（状态机驱动设计）表列出 L2/L3/L1/L5 四模块的状态机，L0 不在此列。L0 作为基础服务层，其自身运行状态（INITIALIZING → RUNNING ↔ DEGRADED → SHUTDOWN）未被形式化为状态机。L0 §5.3 描述了降级行为但未用状态机语言组织。考虑到 L0 是单例服务、状态变迁简单（启动→运行→宕机→恢复），无显式状态机可接受，但与 P14 "关键模块均形式化为显式状态机" 的表述存在差距。
- **建议修正**：在 P14 或 L0 文档中明确：L0 状态简单（运行/不可达二元），无需形式化状态机。或在 L0 补充简化的三态：INITIALIZING → RUNNING ↔ DEGRADED（对齐 L0Client 的降级模式）。

#### P-F3：PAUSE 时多活跃任务的 target_task_ids 消歧依赖 IA 但未在 IA 提示词示例中覆盖

- **严重等级**：P3（低）
- **涉及文档**：
  - `L2-Agent编排中枢.md` §6.2 PAUSE 管道：`target_task_ids: [t1]`
  - `details/prompts/IA系统提示词.md`
- **问题描述**：PAUSE 操作需要 `target_task_ids` 指定暂停哪个任务。当会话中有多个活跃任务时，用户说"等一下"（未指定对象），IA 需自行推断或发问澄清。当前 IA 提示词中的决策树和 12 个示例未覆盖此多任务消歧场景。虽可通过 IA 的通用 reply 澄清机制处理，但缺少显式指导可能导致 IA 在多个候选任务间随机选择。
- **建议修正**：在 IA 系统提示词示例中增加：当 user message 为 PAUSE 意图但 target_task_ids 不明确时，IA 应通过 reply 向用户确认"您想暂停哪个任务？① 查航班 ② 订酒店"，而非自行猜测。

---

### 设计原则交叉验证结果

对 16 条原则逐条验证其在设计文档中的落实情况：

| 原则 | 验证结果 | 备注 |
|------|:---:|------|
| P1 严格分层 | ✅ | L0-L6 边界清晰，(不)做事项均有文档 |
| P1.1 L1/L2 队列 | ✅ | 架构总设计 §3 #10，L1 §3 |
| P1.2 L2/L3 服务调用 | ✅ | L3 §1 明确"是服务不是 Agent" |
| P2 L0 唯一枢纽 | ✅ | 跨层调用图一致（画图 §2.2） |
| P3 队列驱动解耦 | ✅ | 实施到位 |
| P4 链式委派 | ✅ | 9 种消息类型 + 有限事件总线 |
| P5 安全优先 | ✅ | 五级 danger_level，三层后端 |
| P6 确认归属 L2 | ✅ | pending_confirms 三类来源 |
| P7 双层后悔保护 | ✅ | has_side_effects + regret_level |
| P8 路径权限模型 | ✅ | L3 §9 判定算法完整 |
| P9 SessionKey 6 字段 | ✅ | 全层统一 |
| P10 记忆守门人 | ✅ | 权限表完整 |
| P11 M0-M3 分层隔离 | ✅ | 分区键清晰 |
| P12 v1 最小化 | ✅ | 9 项延后明确列出 |
| P13 降级可运行 | ✅ | 7 层降级表完整 |
| P14 状态机驱动 | ⚠️ | L0 无形式化状态机（见 P-F2） |
| P15 类型安全 | ⚠️ | IAHints.adapter_hints 裸 dict（见 P-F1） |
| P16 可观测性 | ✅ | 错误码 + 结构化日志 + trace_id |

**已记录的张力**（设计原则 §六）：T1（路径权限 vs 动态共享）、T2（队列解耦 vs 发送确认）、T3（记忆守门 vs 子 Agent 信息价值）——全部有建议且 v1 范围内合理。

**未发现新的原则间张力**。16 条原则与设计文档总体一致，仅 P14 和 P15 各有一个 P3 级轻微偏离。

---

## Round 2 统计摘要

| 类别 | P1（严重） | P2（中等） | P3（低） | 合计 |
|------|:---:|:---:|:---:|:---:|
| A. 矛盾（残余） | 0 | 0 | 1 | **1** |
| B. 模糊/未定义（新增） | 0 | 0 | 1 | **1** |
| C. 遗漏/缺失（新增） | 0 | 0 | 2 | **2** |
| **合计（新增）** | **0** | **0** | **4** | **4** |

---

## 累积统计（Round 1 + Round 2）

| 类别 | Round 1 | Round 2 新增 | A-1 残余 | 修正后剩余 |
|------|:---:|:---:|:---:|:---:|
| A. 矛盾 | 0+1 | 1 | 1 | 1 |
| B. 模糊 | 3+6+2 | 1 | — | 1 |
| C. 遗漏 | 2+5+2 | 2 | — | 2 |
| D. 边界条件 | 0+3+1 | — | — | 0 |
| E. 跨层依赖 | 0+0+2 | — | — | 0 |
| **合计** | **27** | **4** | **1** | **4** |

> **结论**：27 项已有问题中 26 项完全修正、1 项（A-1）部分修正。Round 2 设计原则交叉验证新增 4 项 P3 级发现。**剩余未解决问题共 5 项（均为 P3），属于详设阶段可自然解决的细节**，不阻塞概设→详设推进。

---

## Round 2 修正完成（2026-05-23）

> 上一轮剩余 5 项 P3 级别问题已在本次迭代全部修正。

| ID | 修正方案 | 涉及文档 |
|----|---------|---------|
| A-1-bis | M0 单位说明：Dreaming "轮" = IA 对话轮次（1轮=2条），"20 轮"即 40 条；触发在 cap 裁剪前执行。§5.3 触发条件注明换算与执行时序 | L4 §4, §5.3 |
| P-F1 | 新增 `IAHints` dataclass（5 字段完整定义），含 `memory_degraded: bool`；`adapter_hints` 标注为平台动态元数据 | L2 §3.2；IA提示词 ⑦ hints 描述同步更新 |
| P-F2 | 设计原则 P14 补充：L0（二元可达/不可达）/L4（服务层）/L6（启动时注入）无形式化状态机需求说明 | 设计原则.md P14 |
| P-F3 | IA 提示词新增示例 6-bis：PAUSE + 多活跃任务 → reply 请求用户选择，而非自行猜测 | IA系统提示词.md 示例 6-bis |

### 最终状态

| 指标 | 值 |
|------|-----|
| 已有问题修正率 | **27/27（100%）** |
| Round 2 新增问题修正率 | **4/4（100%）** |
| 累积问题总数 | **31** |
| 累积修正总数 | **31** |
| 剩余未解决问题 | **0** |
| 设计原则验证 | **16/16 通过**（含 2 项 P3 级轻微偏离已修正） |
| 阻塞概设→详设的 P1/P2 问题 | **0** |

> **概设阶段设计审查完成。** 所有矛盾、模糊点、遗漏边界场景已修正或标注。设计文档足以支撑下一步详细设计和代码开发。

ANALYSIS_COMPLETE
