# Ambiguities — 待澄清问题清单

> **文档说明**：以下问题来源于对 `docs/discussion/` 下设计讨论记录的综合分析。已解决问题标注 ✅，未解决问题仍保留。
> **最后更新**：2026-05-22（基于 verified-issues-sorted.md 渐进式修正）

---

## 已解决汇总（2026-05-22）

| § | 问题 | 状态 | 解决方案 |
|---|------|:---:|------|
| §1 | WeChat/QQ 范围 | ✅ | v1 不实现，架构占位 |
| §2 | 配置热加载 | ✅ | v1 不实现 |
| §3 | L3 内置工具清单 | ✅ | 11 个工具 + danger_level 默认值；接口签名已定 |
| §4 | Skills Registry 设计时机 | ✅ | 概要设计阶段确定接口与数据模型；L6 配置节；L2 §9 已补充 |
| §5 | role_id 绑定机制 | ✅ | bot 级别；L6 `adapters.<platform>.bots[].role_id` |
| §6 | SessionRegistry 共享 | ✅ | 移至 L0（全局关系注册中心） |
| §7 | L1→L2 回调模式 | ✅ | 队列模式 |
| §8 | regret_level | ✅ | L6 预设 + PlanAgent 上调；双层检查 |
| §9 | 文档范围 | ✅ | 新建 details/prompts/ 目录 |
| §10.1 | INDEPENDENT + 空 active_tasks | ✅ | spawn PlanAgent（并行） |
| §10.2 | L4 层编号混淆 | ✅ | 改名 M0/M1/M2/M3 |
| §10.3 | PAUSE/RESUME 支持 | ✅ | 第 8/第 9 种关系类型；TaskStatus 枚举 |
| §10.4 | attempt_count 耗尽恢复 | ✅ | 自动 PAUSED；RESUME 重置计数重新提问 |
| — | P1-3 SessionKey 序列化 | ✅ | `to_path()`（URL-encoding, PurePosixPath）+ `to_key()`（`:` 分隔）；可逆编码（2026-05-22） |
| — | P1-5 错误码规范 | ✅ | `L{layer}_{module}_{error_name}` 命名；L0/L2/L3/L4 四层代表性错误码 + L2 路由行为（2026-05-22）。D1 重议后改为有意义名称，L2/L4 省略单模块前缀（2026-05-22） |
| — | P1-6 TaskType 枚举 | ✅ | 7 种类型；IA 可选输出 task_type；L6 regret config 契约（2026-05-22） |
| — | P2-11 日志规范 | ✅ | 结构化 JSON 核心字段；级别约定；各层最小事件清单；审计/运维日志分离（2026-05-22） |
| — | TODO-STATEMACHINE | ✅ | L2（会话级+任务级）、L3（执行）、L1（连接）、L5（调度）状态机已形式化（2026-05-22） |
| — | design-review-after-fix.md O7/N11 | ✅ | §10.3.D 澄清 L5 实际使用 `include_paused=False`（2026-05-22） |

> 以上问题的修正已同步到各设计文档，详见各文档末尾的 "修正记录" 小节。

---

## §1 WeChat / QQ 适配器的范围与优先级

**现象**：架构总图中的 L1 层列出了 WeChat / QQ / Telegram 适配器，但：

- `架构设计.md §2.13` 仅设计了 Telegram + Discord 适配器
- `架构设计-讨论状态.md` 中标注："微信/QQ 待后续扩展"
- 微信对接涉及多种形态（个人号、公众号、企业微信），技术路径差异大

**问题**：

1. WeChat / QQ 适配器是否应在 v1 阶段实现？还是仅保留架构占位，后续版本再考虑？
2. 如果是 v1 范围，预期的微信接入路径是什么（WeChat 个人号 bot？企业微信应用？）？
3. 微信的 SDK/协议约束（如 webhook 不可用、需长连接维持登录态）可能影响 L1 的 BaseAdapter 接口设计——是否需要现在就为这些约束预留扩展点？

**答复**：v1不实现，仅保留架构占位，后续版本再考虑。后续版本预期的微信接入路径是WeChat 个人号 bot。不需要现在就为这些约束预留扩展点。

---

## §2 配置热加载的真实需求

**现象**：多个文档之间存在表述不一致：

| 来源 | 表述 |
|------|------|
| `架构设计.md §2.12` | "不做热加载基础设施。配置在进程启动时一次性加载，修改需重启。" |
| `架构设计.md §2.9` (规则学习管道) | "L6 配置变更 → MainAgent 的 CancelMatcher / ConfirmMatcher 自动刷新，无需重启。" |
| `AGENTS.md` (Pending design areas) | "配置热加载（runtime, incl. rules）⏳ Not started" |

**分析**：存在三种配置场景的"热加载"需求不同：
- a) 规则文件（cancel_keywords / confirm_patterns）：RuleLearner 自动产出规则后，是否真的需要立即生效而不重启？
- b) 一般配置（session / concurrency / sandbox 参数）：是否需要运行时修改？
- c) 敏感配置（token / endpoint）：是否需要运行时轮换？

**问题**：
1. 规则热加载的具体范围是什么？仅限 `cancel_keywords` / `confirm_patterns`，还是包含 `danger_levels` 等其他运行时安全策略？
2. 如果仅规则可热加载、其他配置需重启，应在文档中明确这一分界线。
3. 热加载机制本身是否需要设计（文件 watcher？SIGHUP？管理 API？），还是留到实现阶段？

**答复**：v1不实现规则热加载。设计和实现放到后续版本考虑。

---

## §3 L3 内置工具模块化的期望范围

**现象**：`架构设计.md §3.12` 标注为"待细化"，"设计原则已定，具体接口留待编码时参考现有工具链"。但文档中也给出了一个工具清单（草案）：

| 工具名 | 说明 |
|--------|------|
| `file_read_with_hash` | 哈希锚定读取 |
| `file_edit` | 哈希锚定编辑 |
| `file_write` | 全量覆写 |
| `file_append` | 追加内容 |
| `grep_search` | 文本搜索 |
| `glob_list` | 文件匹配查找 |

**问题**：
1. 以上 6 个工具是否为 v1 实现的完整清单？是否需要增减？
2. `file_edit` 的哈希锚定编辑机制（参考 OpenCode 的 hashread/hashedit）——这个复杂度是在概要设计阶段确定接口，还是留到详细设计/实现阶段？
3. 这些内置工具是否需要与 MCP 协议兼容（即是否可以作为 MCP Server 对外暴露）？
4. `danger_level` 默认值是否已经确定（文档给出了草案，标注了"默认危险等级"）？

**答复**：

1. v1 内置工具清单：6 个是否完整？需要增减？
   文档草案的 6 个工具聚焦在**文件读取（哈希锚定）、编辑、写入、追加、搜索、列表**，已覆盖最基本的文件操作闭环。但对照真实 agent 操作场景，可能还需要：

| 缺失场景                      | 建议工具（v1 可选）                                          |
| ----------------------------- | ------------------------------------------------------------ |
| 删除文件/目录                 | `file_delete`（实现时设计为mv到trash，不实际删除，与file_move独立） |
| 移动/重命名                   | `file_move`                                                  |
| 创建目录                      | `mkdir`（或并入 `file_write` 语义？不清晰）                  |
| 获取文件元数据（大小、mtime） | `file_stat`                                                  |
| 读取目录结构（树形）          | `tree_list`（或增强 `glob_list`）                            |

建议：**v1 保留这 6 +5个**，但预留扩展点；同时在 `ToolRegistry` 中允许 L6 配置额外注入 Shell/Python 内置工具，避免硬编码。

2. 建议**概要设计阶段定出高层接口（输入/输出/错误码），实现细节留到详细设计/编码阶段**。

   理由：

   - 哈希锚定编辑的核心价值是 **防止“读后改”冲突**：用户提供原始文件内容的哈希，L3 执行编辑前校验当前内容哈希是否匹配，否则返回 `snapshot_stale`。
   - 概要设计应明确：
     - `params` 中需要 `path`, `old_hash`（或 `old_content_hash`）, `edit_instruction`（如替换模式、补丁格式）。
     - 返回 `ActionResult` 包含 `new_hash`、实际修改范围。
     - 冲突时返回 `status="snapshot_stale"` 并携带期望的新哈希。
   - **实现细节**（如 diff 算法、补丁格式、行级 vs 字符级编辑）可以留到详细设计阶段，参考 OpenCode 但不必照搬。

   文档中已提到“哈希锚定读取/编辑”，说明设计原则已定，接口签名值得在概要设计文档中补一笔示例（例如 `file_edit` 的 params schema），否则 L2 开发者无法构造请求。

3. 不需要，不考虑。

4. 以下是基于操作风险和安全原则的**完整内置工具默认危险等级表**，包含原始 6 个工具以及建议补充的工具。

    4.1 原始 6 个工具的默认等级（重申）

   | 工具名                | 建议 `danger_level` | 理由                                         |
   | --------------------- | ------------------- | -------------------------------------------- |
   | `file_read_with_hash` | `low`               | 只读，无副作用。若含敏感信息可 L6 调高。     |
   | `file_edit`           | `medium`            | 修改文件内容，可能破坏数据但可逆。首次确认。 |
   | `file_write`          | `high`              | 全量覆写，易丢失数据，每次确认。             |
   | `file_append`         | `medium`            | 追加风险低于覆写，但仍修改文件。             |
   | `grep_search`         | `low`               | 搜索内容，风险较低。                         |
   | `glob_list`           | `none`              | 仅列出文件名，无内容暴露。                   |

   4.2 建议补充工具的默认等级

   | 工具名        | 建议 `danger_level` | 理由                                                      |
   | ------------- | ------------------- | --------------------------------------------------------- |
   | `file_delete` | `high`              | 删除不可逆，属于高风险操作，每次确认。                    |
   | `file_move`   | `medium`            | 移动/重命名可能破坏路径依赖，但数据不丢失。首次确认即可。 |
   | `mkdir`       | `low`               | 创建目录，除非在敏感系统路径，否则风险低。                |
   | `file_stat`   | `none`              | 仅读取元数据（大小、mtime），无内容暴露。                 |
   | `tree_list`   | `none`              | 仅列出目录树结构（路径名），无文件内容。                  |

   4.3 重要使用说明

   - **所有默认值均可被 L6 配置按工具粒度覆盖**（符合文档 §6.1 原则）。  
     例如：若 `file_stat` 暴露了敏感路径信息，运维可在配置中心将其提升为 `low` 或 `medium`。

   - **`none` 与 `low` 的区别**：  

     - `none`：完全跳过确认，也不强制审计（但 L4 审计仍会记录）。  

     - `low`：无需确认，但**强制写入审计日志**（适用于“虽无风险但需留痕”的操作）。

   - **自由模式（Shell/Python 自由执行）** 强制 `danger_level="high"`，不受此表影响。

   - v1 实现时，这些默认值应作为 **L3 内置工具注册时的基线**，并在 L3 启动时从 L6 配置中心读取覆盖值。

---

## §4 Skills Registry 的设计时机与归属

**现象**：`架构设计.md §3.6` 定义了 Skills / Tools / Prompts 三者的归属：

| 概念 | 归属层 |
|------|--------|
| Tool | L3 |
| Skill | L2 |
| Prompt | L2 |

但 Skills 注册表的具体设计被多处标注为"待 Skills 方向讨论时确认"、"暂不纳入 schema"。

**问题**：

1. Skills Registry 是否应该在概要设计阶段确定（因为是 L2 PlanAgent 的核心依赖），还是留到详细设计？
2. Skill 的"含工具型"（指令部分在 L2，可执行部分在 L3）——这种跨层复合体在注册表中如何表达？是否需要一个 L2 可见的 Skill 描述，其中引用 L3 的 Tool？
3. 启动前扫描 `*.skill.yaml` 的注册策略已在 §2.12 中提及——这个策略是否已经确认？如果是，应写入 L6 配置文档。

**答复**：见 ：[Ambiguities-Skills-Registry的设计时机与归属.md](./Ambiguities-Skills-Registry的设计时机与归属.md)

---

## §5 role_id 与 Adapter 的绑定机制

**现象**：讨论记录中多处描述了 `role_id` 的确定链：

```
L6 配置 → L1 Adapter 实例（绑定 role_id）→ L2 MainAgent（继承）→ L4 记忆分区
```

但在当前的 L6 配置 schema (`架构设计.md §2.12`) 中，adapter 段**看不到 `role_id` 字段**：

```yaml
adapters:
  telegram:
    token: "${TG_TOKEN}"
    webhook_url: "${WEBHOOK_URL}"
    # ← 没有 role_id
```

而在 L4 Key 分层模型 (`§2.8.2`) 中，`role_id` 确定链图示为：

```
L6 配置 → adapters.telegram.bots[0].role_id → L1 Adapter → L2 MainAgent → L4
```

**问题**：
1. `role_id` 应该配置在哪里？是在 adapter 级别（每个平台一个 role），还是在 bot 实例级别（同一平台多个 bot 可不同 role）？
2. 如果同一平台有多个 bot（如 Telegram 有"工作助理"和"个人助理"两个 bot），它们是否应通过不同的 `role_id` 隔离记忆？当前 schema 是否支持？
3. 如果 `role_id` 是 bot 级别的，L6 schema 的 adapter 段应改为类似：

```yaml
adapters:
  telegram:
    bots:
      - token: "${TG_WORK_TOKEN}"
        role_id: "work_assistant"
      - token: "${TG_PERSONAL_TOKEN}"
        role_id: "personal_assistant"
```

这种层级结构是否合适？

**答复**：见 ：[关于session_key的模型.md](./关于session_key的模型.md)

---

## §6 多进程部署下的 SessionRegistry 共享

**现象**：`架构设计.md §2.18.9` 中 L5 需要通过 SessionRegistry 查询活跃会话列表：

```python
sessions = await session_registry.list_active()
```

当前文档明确标注：
> 多进程模式下，SessionRegistry 由 L2 进程维护，L5 通过 UDS 或共享数据结构查询。

**问题**：

1. "UDS 或共享数据结构"——哪个方案更优先？UDS 需要 L2 进程额外暴露一个查询端点；共享数据结构（如 Redis）引入了外部依赖。
2. SessionRegistry 需要存储什么信息（仅 session_key 列表？还是包含 user_id、role_id、最后活跃时间等元数据）？
3. 这与 L2 的 Agent 状态持久化（文件系统 `~/.assistant/states/`）的关系是什么——SessionRegistry 是状态文件的索引，还是独立维护的数据结构？

**答复**：见 ：[关于session_key的模型.md](./关于session_key的模型.md) 将 SessionRegistry 功能移至L0。

---

## §7 BaseAdapter 接口中 `on_message` 回调的确定

**现象**：在 `架构设计记录-历史文件.md`（早期讨论）中，BaseAdapter 定义了一个回调模式：

```python
def on_message(self, handler: Callable[[StandardMessage], Awaitable[None]]): ...
```

而在后期的 `架构设计.md §2.13` 中，BaseAdapter 的正式定义**仍然是这个模式**。

**问题**：
1. 这个回调模式是否最终确认？还是说 L1 应该改为直接将消息推入消息队列（而不是通过回调通知 L2）？
2. 如果是回调模式，回调的注册时机和生命周期是什么？L2 启动时注册，L2 关闭时取消？
3. 如果是消息队列模式，L1 是否需要感知队列的存在？还是由 L2 的调度器负责连接两端？

> **说明**：这两种模式的核心区别在于 L1 是否感知 L2 的存在。回调模式意味着 L2 向 L1 注册；队列模式意味着 L1 和 L2 通过中间件解耦。当前文档更倾向于"消息队列 + 按会话分区"模式（见积压分流策略），但接口定义仍沿用回调模式。需要确认最终方案。

**答复**：队列模式。回调模式的用法需要讨论（很可能不使用，讨论后决定）。

---

## §8 CANCEL 确认中 `regret_level` 的来源

**现象**：`架构设计.md §2.10` 中 `should_confirm_cancel()` 使用了 `task.regret_level`：

```python
if task.regret_level == RegretLevel.NONE:
    return False
```

**问题**：
1. `regret_level`（none / low / medium / high）应该由谁设置？是在 L6 配置中按 task type 预设，还是 PlanAgent 在运行时动态判断？
2. `regret_level` 与 `has_side_effects` 的关系是什么？文档说"后悔成本"和"副作用"是两层独立检查，但两者似乎有重叠——一个"regret_level=high"的操作大概率也有 side effects。

**答复**：

1. **`regret_level` 由谁设置**：L6 配置按 `task_type` 预设默认值，PlanAgent spawn 时继承。PlanAgent 在运行时可以上调（如检测到高风险操作），但不可下调。这样保证可预测性和可审计性。
   ```yaml
   # L6 配置示例
   task_regret_defaults:
     search: none
     code_generation: low
     file_operation: medium
     external_api: high
     payment: high
   ```

2. **`regret_level` 与 `has_side_effects` 的关系**：两层独立检查，语义明确区分：
   - `has_side_effects`（硬门槛）：L3 执行后在工具调用产生副作用后自动标记。不可跳过确认。例：已发出付款请求、已执行删除。
   - `regret_level`（软门槛）：任务本身的价值判断，medium/high 时触发确认，但可被用户 `quick_cancel_mode` pref 全局覆盖。例：查资料花了 10 分钟但没对外写任何东西 → `has_side_effects=False` 但 `regret_level=medium`。
   
   取消确认逻辑：
   ```
   if has_side_effects:           → 必须确认（硬门槛）
   elif regret_level in (medium, high):  → 建议确认（软门槛，可跳过）
   else:                          → 直接取消
   ```

---

## §9 文档范围确认

**问题**：
1. 以上概要设计文档的结构（1 份总文档 + 6 份分文档）是否符合预期？是否需要调整层次或增加/合并文档？
2. 是否需要额外的"细节文档"目录 (`docs/design/details/`)？目前概要设计中包含了少量必需的代码级描述（如 data class 定义）——是否需要将这些抽取到细节文档中？
3. 讨论记录中的 IA 系统提示词（约 3000 tokens，含 12 个示例）是否应作为独立的提示词设计文档放入 `docs/design/` 或 `docs/design/details/`？

**答复**：

1. 符合预期。
2. 待详细设计阶段建立详细设计目录。不需要。
3. 是。另外建立 `docs/design/details/prompts`目录。

---

## §10 其他零散问题

| # | 问题 | 上下文 |
|---|------|--------|
| 10.1 | L2 MainAgent 的 `INDEPENDENT` + 空 `target_task_ids` 时，是否自动 spawn PlanAgent？文档中 `架构设计.md §2.5.1` 末尾提到"路由表尚未细化此行为"。 | IA 输出 `INDEPENDENT` 且 `active_tasks=[]` 时 |
| 10.2 | L4 的 layer 编号与架构层编号容易混淆（L4 是记忆管理层，但记忆又分 Layer 0-3）。是否需要重新命名记忆的层级以避免歧义？ | 当前文档中 L4 = 记忆管理层（六层架构第 4 层），但 L4 内部又有 Layer 0-3（四层记忆存储） |
| 10.3 | `PAUSE` / `RESUME` 操作是否需要支持？用户说"等一下"时，是否可以挂起任务而非取消？ | 当前设计中只有 CANCEL 和 OVERRIDE，没有 PAUSE 语义 |
| 10.4 | 多轮未响应的 pending_confirms 项：`attempt_count` 耗尽后自动过期，用户能否手动恢复被自动取消的操作？ | 超时策略已定义，但恢复路径未明确 |

**答复**：

10.1 ✅ 已确认。

10.2 ✅ 已确认：记忆子层改名 M0/M1/M2/M3。

10.3 **已确认：采用方案 3（PAUSE + RESUME 作为独立 IA 关系类型）**。

PAUSE 和 RESUME 各自作为 IA 的第 8、第 9 种关系类型（7 → 9），与会话级状态机解耦。PAUSE/RESUME 控制的是**任务级状态**。

| 关系 | IA 决策点 | MainAgent 动作 | 任务归宿 |
|------|----------|---------------|---------|
| `PAUSE` | 第 3 步（终止意图之前）：是否有恢复预期？ | INTERRUPT(SAVE_PARTIAL) → `paused_tasks` | PAUSED |
| `RESUME` | 第 0 步（最优先）：是否指向已 PAUSED 任务？ | 加载 `state_snapshot` → TASK_REQUEST → `active_tasks` | RUNNING |

IA 区分 PAUSE vs CANCEL 的线索：
- "等一下"/"先暂停"/"待会再说" → PAUSE
- "算了"/"不做了"/"取消吧" → CANCEL

新增任务状态枚举（TaskStatus），Agent 基类新增 `status: TaskStatus` 成员：
```python
class TaskStatus(Enum):
    PENDING       = "pending"       # 排队中
    RUNNING       = "running"       # 执行中
    INTERRUPTING  = "interrupting"  # 中断级联进行中
    PAUSED        = "paused"        # 暂停，保留 state_snapshot
    COMPLETED     = "completed"     # 完成
    CANCELLED     = "cancelled"     # 终止
    FAILED        = "failed"        # 异常
```

L0 不受影响：PAUSED 任务的 agent 仍注册在 L0，`list_active_sessions()` 包含有 PAUSED 任务的 session（对 L5 定时任务正确）。注意：L5 实际调用 `list_active_sessions(include_paused=False)`，仅向含 ACTIVE 状态 agent 的 session 注入虚拟消息——PAUSED 会话不会收到定时任务触发。

10.4 **已确认**。`attempt_count` 耗尽后自动转 PAUSED：
- status → `"paused"`
- 关联任务 INTERRUPT(SAVE_PARTIAL) → PAUSED
- reply："刚才的问题还没收到你的回答，我先暂停这个任务。随时说'继续'来恢复。"
- 用户手动 RESUME → 恢复执行

---

## 确认请求

请针对以上问题逐一确认或选择。对于可以快速决策的问题，直接在回复中给出结论即可。对于需要进一步设计的问题，请说明期望的方向。
