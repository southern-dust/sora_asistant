# session_key 模型与关联设计（最终版）

> **状态**：已定稿。以下为多轮讨论对齐后的统一最终版本，替代此前文档中的分散讨论。
> **生效范围**：`L0-基础服务.md`、`L1-多渠道接入网关.md`、`L2-Agent编排中枢.md`、`L3-安全执行引擎.md`、`L4-记忆管理.md`、`L6-配置中心.md`、`架构总设计.md`

---

## 核心结论

| # | 结论 |
|---|------|
| 1 | 会话唯一标识 `SessionKey` 包含 6 字段：`(adapter_name, room_id, sub_room, user_id, role_id, type)` |
| 2 | 一个 SessionKey 对应一个 MainAgent 实例（懒加载，生命周期与会话绑定） |
| 3 | MainAgent 按需 spawn PlanAgent；PlanAgent 可 spawn 子 Agent（v1 深度限制 = 1） |
| 4 | PlanAgent 与子 Agent 拥有全局唯一 `agent_id`（UUID），在 spawn 时向 **L0 注册** |
| 5 | 工作区隔离：同 session 内路径层级自动判定权限；跨 session / 外部目录共享需 L6 显式声明 |
| 6 | 短期记忆以 `SessionKey` 为分区键；长期记忆以 `(role_id, canonical_user_id)` 为键；群聊通过 `author_id` 区分个人/群组事实 |

---

## 1. SessionKey 最终模型

```python
from typing import Literal

@dataclass(frozen=True)
class SessionKey:
    adapter_name: str                          # "telegram", "discord"
    room_id: str                               # 私聊时为 user_id，群聊时为 chat_id / guild_id
    sub_room: str | None                       # Telegram topic_id, Discord channel_id, Slack thread_ts
    user_id: str | None                        # 私聊时有值，群聊时为 None 表示"全体可见"
    role_id: str                               # L6 配置的 bot 角色，如 "work_assistant"
    type: Literal["direct", "group", "topic", "channel"]  # 会话类型，构造时显式指定
```

**示例**：

| 场景 | adapter_name | room_id | sub_room | user_id | role_id | type |
|---|---|---|---|---|---|---|
| Telegram 私聊，工作助理 | telegram | "12345" | None | "12345" | "work_assistant" | direct |
| Telegram 群聊，个人助理 | telegram | "-100123" | None | None | "personal_assistant" | group |
| Telegram 群内 topic | telegram | "-100123" | "topic1" | None | "work_assistant" | topic |
| Discord DM，工作助理 | discord | "67890" | None | "67890" | "work_assistant" | direct |
| Discord 频道，游戏助手 | discord | "guild_111" | "channel_222" | None | "game_helper" | channel |

**为什么必须包含 `role_id`**：
- 同一适配器、同一房间、同一用户，可能同时有多个 bot。不区分 `role_id`，记忆会互相污染。
- 用户与不同 bot 的交互应视为不同会话，记忆隔离是合理需求。

**为什么增加 `type`**：
- 提升可读性和索引效率。可从其他字段推导，但构造时显式指定，避免推导歧义。

---

## 2. SessionKey 序列化规则

SessionKey 需要在两个场景中序列化为字符串：
1. **文件系统路径**：作为工作区路径组件（§5.1）
2. **字典键**：L0 内部索引（`_session_roots`）和消息队列路由键

### 2.1 `to_path()` — 路径序列化

```python
def to_path(self) -> PurePosixPath:
    """将 SessionKey 序列化为安全的文件系统路径。

    编码规则：
    - 每个字段 URL-encode（`urllib.parse.quote(str(v), safe='')`）
    - None 字段编码为 `_`
    - 字段以 `/` 拼接
    - 返回 PurePosixPath

    示例：
        SessionKey("telegram", "-100123", None, None, "work", "group")
        → PurePosixPath("telegram/-100123/_/_/work/group")
    """
```

**设计要点**：
- **URL-encoding 保证文件系统安全**：`adapter_name` 和 `role_id` 可能含特殊字符，`room_id` 可能为负数（Telegram supergroup `-100123`），URL-encoding 后均为安全字符
- **可逆性**：URL-encoding 是可逆变换，路径可还原为原始字段值（见 §2.3）
- **None → `_`**：明确区分"值为空"和"值为字符串 `_`"（后者会被编码为 `%5F`）
- **返回 PurePosixPath**：与项目路径约定一致（L0 AgentNode.workspace_path、L3 工作区计算均使用 PurePosixPath）

### 2.2 `to_key()` — 字典键序列化

```python
def to_key(self) -> str:
    """将 SessionKey 序列化为字典键（用于 L0 内部索引、消息队列路由）。

    编码规则：
    - 每个字段 URL-encode（同 to_path()）
    - None 字段编码为 `_`
    - 字段以 `:` 拼接（区分于路径分隔符 `/`）

    示例：
        SessionKey("telegram", "-100123", None, None, "work", "group")
        → "telegram:-100123:_:_:work:group"
    """
```

**设计要点**：
- **与 `to_path()` 共享编码规则**：URL-encoding + None→`_` 保持一致，仅分隔符不同（`/` vs `:`）
- **分隔符 `/` vs `:`**：`/` 用于路径层级，`:` 用于扁平键（避免误解为文件路径）
- **长度可控**：6 字段编码后长度一般在 50-150 字节，远低于文件系统和 dict key 的长度限制

### 2.3 可逆性与边界条件

| 场景 | 原始值 | 编码后 | 备注 |
|------|--------|--------|------|
| 正常字符串 | `"work_assistant"` | `"work_assistant"` | 无特殊字符，不触发编码 |
| 负数 room_id | `"-100123"` | `"-100123"` | `-` 不是 URL 保留字符，无需编码 |
| 特殊字符 | `"my bot#1"` | `"my%20bot%231"` | 空格 → `%20`，`#` → `%23` |
| None 字段 | `None` | `"_"` | 与字符串 `"_"` 区分（后者编码为 `%5F`） |
| Unicode | `"テスト"` | `"%E3%83%86%E3%82%B9%E3%83%88"` | UTF-8 → URL-encoding |

**关于可逆性**：
- `to_path()` 和 `to_key()` 均为可逆编码。路径/键可还原为原始 SessionKey。
- 但 **v1 概设阶段不要求实现反向解析函数**（`from_path()` / `from_key()`）。原因：
  - 路径的主要用途是 L0/L3 通过 `get_workspace_path()` 查询，而非手动解析
  - L0 内部直接持有 `SessionKey` 对象，不需要从键反解析
  - 若未来需要（如调试工具），URL-encoding 的可逆性保证了可行性

### 2.4 使用场景汇总

| 调用方 | 方法 | 场景 |
|--------|------|------|
| L0 | `to_key()` | `_session_roots` dict 键 |
| L0 | `to_path()` | `AgentNode.workspace_path` 计算（拼接 `workspace_root` + 序列化路径） |
| 消息队列 | `to_key()` | 按 session_key 路由消息到 L2 进程 |
| L3 | `to_path()` | 通过 `L0.get_workspace_path()` 间接使用（见 §6） |
| 日志/调试 | `to_path()` | 人类可读的会话标识 |

---

## 3. 组件生命周期与关系

| 组件 | 标识符 | 生命周期 | 与 SessionKey 的关系 |
|---|---|---|---|
| Adapter (L1) | bot 实例 | 进程级，随配置启动/停止 | 持有 `role_id`，收到消息后构造 `SessionKey` |
| MainAgent (L2) | 绑定 `SessionKey` | 懒加载，从第一条消息到超时/删除 | 1:1 对应，持有 `SessionKey` |
| PlanAgent (L2) | `agent_id` (UUID) | MainAgent 按需创建，任务结束销毁 | 继承父 `SessionKey`，spawn 时向 L0 注册 |
| 子 Agent | `agent_id` (UUID) | PlanAgent 按需创建，任务结束销毁 | 继承父 PlanAgent 的 `SessionKey`，spawn 时向 L0 注册 |
| L0 映射表 | 全局 | 进程级，与 L0 同生命周期 | 存储 `agent_id → SessionKey` 等关系 |

**关键规则**：

- **MainAgent 懒加载**：仅在收到对应 `SessionKey` 的消息时才创建或恢复（从文件系统状态快照）。空闲超时后挂起到磁盘。
- **Agent 深度限制**：v1 限制为 **1**（PlanAgent → 子 Agent，子 Agent 不可再 spawn 孙 Agent）。树形深度 >1 留后续版本。
- **注册时机**：PlanAgent / 子 Agent 被 spawn 后，创建者立即调用 `L0.register_agent(agent_id, parent_agent_id, session_key)`。

---

## 4. L0 全局映射表（关系注册中心）

L0 为单例基础服务，同时支持本机直接调用和多进程 IPC（UDS + JSON 帧，与 L3 / L4 通信方案一致）。提供 Agent 间关系查询能力，避免各层自行维护映射表。

### 4.1 L0 维护的 Agent 树结构

L0 以 **每 session 一棵独立的 AgentNode 树** 替代原先的三张分离映射表。

| 字段 | 类型 | 用途 |
|------|------|------|
| `agent_id` | `str` | 主键，全局唯一 |
| `parent_agent_id` | `str \| None` | 父节点（None = 树根 MainAgent） |
| `session_key` | `SessionKey` | 所属会话 |
| `agent_type` | `AgentType` (枚举) | MAIN / PLAN / SUB |
| `status` | `AgentStatus` (枚举) | ACTIVE / PAUSED / TERMINATED（L0 简化状态） |
| `workspace_path` | `PurePosixPath \| None` | 注册时计算；MainAgent 为 None |
| `children` | `set[str]` | 子 agent_id 集合，支持级联操作 |

L0 内部通过 `_agents: dict[str, AgentNode]` 维护所有节点，通过 `_session_roots: dict[str, str]` 提供 session 级快速索引。

### 4.2 L0 对外接口

```python
class L0Registry:
    # ── 注册 / 注销 ──
    async def register_agent(
        agent_id: str,
        parent_agent_id: str | None,
        session_key: SessionKey,
        agent_type: AgentType,         # MAIN / PLAN / SUB
        workspace_root: PurePosixPath, # 来自 L6 全局配置
    ) -> AgentNode: ...

    async def unregister_agent(agent_id: str) -> None:
        """级联注销所有子孙 agent。"""

    # ── 状态管理 ──
    async def update_agent_status(
        agent_id: str, status: AgentStatus
    ) -> None: ...
    """L2 在状态变迁时通知 L0。AgentStatus 为简化三态枚举。"""

    async def get_agent_status(agent_id: str) -> AgentStatus | None: ...

    # ── 查询 ──
    async def get_parent(agent_id: str) -> str | None: ...

    async def get_session_key(agent_id: str) -> SessionKey | None: ...

    async def get_root_plan_agent(agent_id: str) -> str | None:
        """递归向上查找顶层 PlanAgent。v1 深度=1 时一步到位。"""

    async def get_workspace_path(agent_id: str) -> PurePosixPath | None:
        """查询 agent 的工作区路径。注册时已计算并存储。MainAgent 返回 None。"""

    async def list_active_sessions(
        include_paused: bool = True
    ) -> list[SessionKey]:
        """返回当前所有活跃会话。include_paused=False 仅返回含 ACTIVE agent 的 session。"""

    async def get_session_agents(session_key: SessionKey) -> list[str]:
        """查询某 session 下所有 agent_id。辅助调试/监控。"""

    # ── 关系变更 ──
    async def replace_parent(agent_id: str, new_parent_id: str) -> None:
        """替换 agent 的父节点。AMEND override 时 PlanAgent 复用场景。"""
```

### 4.3 调用方

| 调用方 | 调用的方法 | 时机 |
|---|---|---|
| L2 | `register_agent` | spawn PlanAgent / 子 Agent 后 |
| L2 | `unregister_agent` | PlanAgent / 子 Agent 结束时 |
| L2 | `update_agent_status` | agent 状态变迁（PAUSE / RESUME / COMPLETED / CANCELLED / FAILED） |
| L2 | `get_parent` / `get_session_key` / `replace_parent` | agent 查询与 AMEND override |
| L3 | `get_root_plan_agent` | 执行 `ActionRequest` 前（确定工作区） |
| L3 | `get_session_key` | 执行 `ActionRequest` 前（确定会话归属） |
| L3 | `get_workspace_path` | 执行 `ActionRequest` 前（获取工作区路径） |
| L3 | `get_agent_status` | 执行 `ActionRequest` 前（校验 agent 未 terminated） |
| L5 | `list_active_sessions` | cron 触发时获取活跃 session 列表，随后向消息队列投递虚拟消息 |

### 4.4 实现策略

- **单进程**：直接内存操作（`dict[str, AgentNode]` + `asyncio.Lock`）
- **多进程**：UDS + JSON 帧封装，与 L3 / L4 通信方案一致
- **持久化**：v1 采用 JSON 快照持久化（`~/.assistant/l0_snapshot.json`），debounce 500ms 异步写，原子 rename。崩溃恢复时 L0 快照与 L2 状态文件交叉校验：若 L2 状态文件比 L0 快照新，以 L2 为准重建 agent 树

---

## 5. 工作区模型

### 5.1 目录结构（同 session 内）

```
{workspace_root}/
  sessions/
    {session_key}/
      uploads/                         # 用户上传文件（所有 PlanAgent 只读）
      runtimes/
        plans/
          {plan_agent_id}/             # PlanAgent 及其子 Agent 可读写
          {plan_agent_id}_finished_ts/ # 已结束 PlanAgent 归档（只读）
```

### 5.2 生命周期

1. MainAgent 启动时创建 `sessions/{session_key}/uploads` 和 `runtimes/`。
2. MainAgent spawn PlanAgent 时，自动创建 `runtimes/plans/{plan_agent_id}/`，PlanAgent 存活期间 **可读写**。
3. PlanAgent 结束时，L2 调用 `L0.unregister_agent` 后，将其目录重命名为 `{plan_agent_id}_finished_{timestamp}`（或保留原名 + 文件系统只读权限）。
4. 正在运行的 PlanAgent 可以 **读取**：
   - `sessions/{session_key}/uploads/`
   - `sessions/{session_key}/runtimes/plans/` 下任何已结束 PlanAgent 的目录
   - 自己的可写目录（自然可读写）
5. 修改/删除非自身 PlanAgent 的目录内容需**向用户请求确认**（`danger_level="high"`），确认后允许。
6. 用户确认时可选择：复制到自己的临时目录 / 直接修改原归档（后者风险自担）。

### 5.3 权限判定逻辑（L3 实现）

```
给定 request.agent_id 和目标路径 target_path：

1. root_plan = L0.get_root_plan_agent(agent_id)
2. session_key = L0.get_session_key(agent_id)
3. writable_prefix = {root}/{session_key}/runtimes/plans/{root_plan}/
4. session_prefix   = {root}/{session_key}/

判定：
  target_path 以 writable_prefix 开头 → 允许写
  target_path 以 session_prefix 开头但不是 writable_prefix → 读允许，写需 confirm_required
  否则 → 拒绝（操作非法）
```

### 5.4 跨 session 工作区共享（L6 显式声明）

同 session 内的路径层级模型可自动处理。**跨 session 共享或外部目录访问**需在 L6 显式声明：

```yaml
sharing:
  access_rules:
    - resource: "workspace:team_project"
      path: "/workspace/shared/team_project"
      conflict_strategy: "optimistic"   # OCC 乐观并发控制
      members:
        - identity: "alice"
          from: "dc:guild_111/channel_dev"
          access: "read_write"
        - identity: "bob"
          from: "*"
          access: "read_only"
```

L3 启动时加载共享规则。当某 `agent_id` 访问文件时，若路径匹配共享规则且 agent 在成员列表中，按规则授予访问权限（覆盖 4.3 中的自动判定）。

---

## 6. L3 执行流程

`agent_id` 是执行单元（PlanAgent 或子 Agent）的全局唯一标识。L3 不存储任何映射表，通过 L0 查询。

**`execute(request)` 步骤**：

1. 查询 L0：
   ```python
   status = await l0.get_agent_status(request.agent_id)
   # → 若 TERMINATED → 拒绝执行
   root_plan_agent_id = await l0.get_root_plan_agent(request.agent_id)
   session_key = await l0.get_session_key(request.agent_id)
   workspace_path = await l0.get_workspace_path(request.agent_id)
   ```
2. 计算工作区路径（基于 workspace_path + root_plan_agent_id，见 §5.3）。
3. 检查 L6 跨 session 共享规则（见 §5.4），如有匹配则按规则授权。
4. 路径判定：只读 / 可写 / 需确认。
5. 若需确认且请求中无有效 `confirmation` 令牌 → 返回 `confirm_required`。
6. 执行动作，更新文件版本号，记录审计日志。
7. 返回 `ActionResult`。

---

## 7. 记忆系统（L4）调整

### 7.1 短期记忆

- **存储键**：完整 `SessionKey`（6 字段复合主键）。
- `MemoryFragment` 新增 `author_id: str` 字段（原始平台用户 ID），群聊场景区分说话人。
- 接口：
  ```python
  async def save_short_term(session_key: SessionKey, fragments: list[MemoryFragment]) -> None
  async def get_working_memory(session_key: SessionKey, limit: int = 50) -> list[MemoryFragment]
  ```

### 7.2 长期记忆与群聊归属

- **个人事实**：即使 `session_key.user_id = None`（群聊），仍使用消息的 `author_id` → `canonical_user_id` 存储。`canonical_user_id` 由 L6 `sharing.identities` 映射。
- **群组事实**：仅当事实明确标记为群组属性（如"团队决定使用 Python"）时，使用 `group:{room_id}` 作为存储键。
- Dreaming 阶段 2：LLM 需感知每条消息的 `author_id`，判断事实归属类型（个人 / 群组）。
- **转发消息**：v1 只存储 `author_id`（转发者），不单独处理 `forwarded_from`。转发消息的作者视为转发者，不影响事实归属。

### 7.3 长期记忆检索

```python
dream_context = await memory_service.get_dream_context(
    session_key=session_key,
    query_hint=...
)
```

L4 内部逻辑：
1. 从 `session_key` 提取 `role_id` 和 `user_id`（若存在）。
2. `user_id` → `canonical_user_id`（L6 映射表）。
3. 以 `(role_id, canonical_user_id)` 查询长期记忆。
4. 同时从短期记忆中获取当前 `session_key` 的最新轮次作为上下文补充。

---

## 8. 需要更新的文档清单（✅ 全部完成 2026-05-22）

以下清单中的全部项已于 2026-05-22 完成。后续更新见各文档的 "修正记录" 小节。

| 文档 | 修改内容 |
|---|---|
| **新建 `L0-基础服务.md`** | 定义 L0Registry 接口（§3.2）、三张映射表、IPC 协议、持久化策略 |
| `架构总设计.md` | 新增 L0 层描述、7 层架构图；更新整体数据流 |
| `L1-多渠道接入网关.md` | 新增 §会话标识模型（SessionKey 6 字段定义与构造规则）；`StandardMessage` 增加 `author_id` 字段；L1→L2 改为队列模式 |
| `L2-Agent编排中枢.md` | MainAgent 懒加载；PlanAgent spawn 时向 L0 注册；子 Agent 深度限制 v1=1 |
| `L3-安全执行引擎.md` | 删除内部映射表；新增 L0 查询流程（§5）；工作区路径计算与权限判定（§4.3）；补充 11 工具 + danger_level 表 + `file_edit` 接口签名 |
| `L4-记忆管理.md` | SessionKey 替换原有 key（§6.1）；MemoryFragment 加 `author_id`（§6.2）；Dreaming 群聊归属；记忆子层改名 M0/M1/M2/M3 |
| `L6-配置中心.md` | `adapters.<platform>.bots[].role_id` 必填；新增 `skills:` 配置节（scan_paths, auto_reload, naming_conflict）；保留跨 workspace 的 `sharing.access_rules`；删除同 workspace 内的共享规则；标注 v1 无热加载 |

---

## 9. 总结对照表

| 概念 | 标识符 | 生命周期 | 主要用途 |
|---|---|---|---|
| 会话 (Session) | `SessionKey` (6 字段) | 首条消息 → 超时/删除 | L4 短期记忆分区；MainAgent 实例标识 |
| MainAgent | 绑定 `SessionKey` | 与会话相同（懒加载） | 对话管理、状态机、spawn PlanAgent |
| PlanAgent | `agent_id` (UUID) | 单个任务执行周期 | L3 资源隔离（工作区、读集、锁） |
| 子 Agent | `agent_id` (UUID) | 单个子任务执行周期 | 同 PlanAgent（共享其工作区） |
| 用户（跨平台） | `canonical_user_id` | 永久 | L4 长期记忆关联键 |
| Bot 身份 | `role_id` | 与 bot 实例同生命周期 | 记忆隔离；SessionKey 组成字段 |
| Workspace | 路径（默认基于 `session_key` + `agent_id`） | 与 PlanAgent 相同 | 文件系统隔离、并发控制 |
| L0 映射表 | 全局内存（AgentNode 树）+ JSON 快照 | 进程级 | Agent 关系查询与状态追踪；跨层解耦 |

此设计保证了：**多 bot 隔离**（role_id）、**会话隔离**（SessionKey）、**任务隔离**（agent_id + 工作区）、**必要的共享**（同 session 路径自动 + 跨 session L6 显式），并以 v1 可实现、可演进为目标。

---

## 10. 修正记录

| 日期 | 依据 | 变更内容 |
|------|------|---------|
| 2026-05-22 | verified-issues-sorted.md P0-1, P0-2, P0-5, P0-6, P3-4 | 1. §4.1 第三表 `session_workspace_map` → Agent 树结构（AgentNode），含 agent_type/status/workspace_path/children（P0-2）<br>2. §4.2 补充 `replace_parent`、`update_agent_status`、`get_agent_status`、`get_workspace_path`、`get_session_agents`（P0-5）<br>3. §4.3 调用方表补充新增方法的调用关系<br>4. §4.4 "必须持久化" → "v1 JSON 快照持久化（debounce 500ms）+ L2 状态文件交叉校验"（P0-1）<br>5. §5.4 access_rules 示例统一为 `identity + from` 格式（P0-6）<br>6. §8 标注 "✅ 全部完成 2026-05-22"（P3-4）<br>7. §9 总结表 L0 行更新 |
| 2026-05-22 | verified-issues-sorted.md P1-3 | 1. 新增 §2 "SessionKey 序列化规则"：定义 `to_path()`（PurePosixPath 输出，URL-encoding，None→`_`）和 `to_key()`（`:` 分隔，字典键）<br>2. 补充可逆性说明与边界条件表<br>3. 所有后续章节编号 +1（§2→§10） |
| 2026-05-22 | design-review-after-fix.md R1/O4/N3 | 1. §6 L3 执行流补全为 4 个 L0 方法调用：新增 `get_agent_status` + `get_workspace_path`（R1/N3）<br>2. adapter_name 注释移除 "qq"（O4） |

