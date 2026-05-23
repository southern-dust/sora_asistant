# 调研报告：OpenCode / OpenClaw 架构模式对 L2↔L3 边界设计的启示

- 日期: 2026-05-17
- 调研范围: OpenCode (`opencode-ai/opencode`), OpenClaw (`openclaw/openclaw`), MCP Python SDK, hermes-agent
- 对应主文档: `架构设计.md §3`

---

## 一、调研对象概览

| 项目 | 定位 | 语言 | 与我们的相关性 |
|------|------|------|-------------|
| **OpenCode** | 开源 AI 编程助手 (75+模型) | Rust + TypeScript | Agent Loop、BaseTool 接口、权限系统 |
| **OpenClaw** | 开源多通道 AI 任务自动化网关 | Node.js | Gateway 架构、exec/code_execution 沙箱、MCP 集成 |
| **hermes-agent** | Nous Research 的 Agent 框架 | Python | MCP Client 实现、动态工具发现 |
| **MCP Python SDK** | 官方 MCP 协议 Python 实现 | Python | ClientSession、tools/list、tools/call |
| **ContextForge** | IBM 的 MCP 联邦网关 | Python | 工具注册表联邦、gRPC→MCP 转换 |

---

## 二、OpenCode 关键架构模式

### 2.1 工具系统：BaseTool 接口

**核心接口**（Rust）：
```rust
trait BaseTool {
    fn Info(&self) -> ToolInfo;        // 元数据 + 参数 schema
    fn Run(&self, ctx: Context) -> Result<ToolResponse, Error>;  // 执行
}
```

**关键设计决策：**
- 工具在启动时显式注册（构造器注入），不做动态扫描
- 工具通过 `context.Context` 接收 SessionID 和 MessageID（权限追踪）
- 工具调用顺序执行（非并行），失败时逐条处理
- 错误处理：权限拒绝 → 同批次所有剩余 tool call 被标记为 cancelled

**对我们的启示：**
- ✅ 我们的 `ToolDef`（name/description/parameters）与 OpenCode 的 `Info()` 完全对应
- ✅ 我们的 `Source` context 追踪（conversation_id + agent_chain）与 OpenCode 的 Context 传播等价
- ⚠️ OpenCode 的**权限拒绝级联**我们之前缺失 → 已补充（§3.7.5）

### 2.2 权限系统：三值模型 + 规则合并

**核心模型：**
```
action ∈ { allow, deny, ask }
ask = 默认行为（安全优先）
```

**规则结构：**
```typescript
interface Rule {
  permission: string;   // 权限类型（如 "bash", "edit"）
  pattern: string;      // 通配符匹配模式
  action: "allow" | "deny" | "ask";
}
```

**三层规则优先级（后到优先）：**
```
Agent 默认权限（最低）
  │ merge（数组拼接）
用户配置权限
  │ merge
Session 运行时权限（最高）
```

**关键安全设计：**
1. **预滤（Preflight Filtering）**：`PermissionNext.disabled()` 在发送 tool list 给 LLM 之前就移除 denied 工具
2. **Batch 批准**：用户选 "always" 后，同 Session 内其他相同类型的待审批请求自动通过
3. **渐进信任**：默认 `ask`，用户可逐步扩大 Agent 自主范围
4. **敏感资源硬保护**：`.env`/SSH keys/GPG keys 等有硬编码的保护策略
5. **Loop 检测**：连续 3 次相同 tool call → 触发 `doom_loop` permission

**对我们的启示：**
- ✅ 我们的 `danger_level`（denied/none/low/medium/high）与 OpenCode 的 `allow/deny/ask` 语义对齐
- ✅ **预滤已补充**（§3.5.5）：`danger_level="denied"` 的工具从 `to_openai_tools_format()` 过滤
- ✅ **Doom Loop 已补充**（§3.8.4）：连续 3 次相同调用触发特殊确认
- ⚠️ OpenCode 的 "always" 批量批准我们可通过 pending_confirms 的 window 机制间接实现
- ⚠️ 敏感资源硬保护我们尚未设计（可在实现阶段补充）

### 2.3 权限系统架构演进

OpenCode 经历了两次权限系统重写：

| 版本 | 特性 | 状态 |
|------|------|------|
| `Permission` (legacy) | type + pattern 模型 | 逐步淘汰中 |
| `PermissionNext` | Rule/Ruleset 模型 + wildcard + 预滤 | 当前主力 |

**PR #6319 的关键变化：**
- `tools` 配置废弃，合并进 `permission` 字段
- 支持对象语法：`{ "bash": { "rm": "deny", "*": "ask" } }`
- Event 重构：`permission.updated` → `permission.asked`
- `always` 授权仅 Session 生命周期，重启后失效（安全优先）

**对我们的启示：**
- OpenCode 也是迭代两版才找到合适模型 → 我们的 danger_level + ToolRegistry 是一次到位的设计
- `always` 不持久化是刻意为之 → 我们的 `ConfirmationToken` 也应考虑过期策略

---

## 三、OpenClaw 关键架构模式

### 3.1 Gateway 架构与执行目标分离

**OpenClaw 的执行层概念：**

```
执行目标（WHERE）：
  host = auto | sandbox | gateway | node

  auto → sandbox（当 sandbox runtime 活跃时）
       → gateway（否则）

执行类型（WHAT）：
  exec（Shell）、code_execution（Python 远程沙箱）
```

**exec 工具的核心参数：**
```typescript
interface ExecParams {
  host: "auto" | "sandbox" | "gateway" | "node";  // WHERE
  elevated: boolean;   // 逃逸沙箱 → host
  security: "full" | "deny";  // 权限模式
}
```

**我们对执行目标的设计映射：**

| OpenClaw | 我们的 L3 |
|----------|----------|
| `host=sandbox` | Shell Backend sandbox_type = "docker" |
| `host=gateway` | Shell Backend sandbox_type = "subprocess" |
| `host=node` | 远程 MCP Server（通过 MCP Backend） |
| `code_execution` | Python Backend（sandboxed exec） |
| `elevated` | 我们的 Shell/Python "自由模式"（需显式配置开启） |

**关键教训：**
1. OpenClaw 犯过的错误：agent 可以修改自己的 exec allowlist（权限提升）——他们正在通过 IPC 拆分 Gateway 来修复（Issue #27259）
2. Sandbox 不是默认开启的——需要显式配置
3. `exec` 的存在意味着文件系统工具限制可以被绕过

**对我们的启示：**
- ✅ 我们在 §3.8.5 已明确记录：Shell 自由模式必须强制 Docker 沙箱
- ✅ L3 是独立服务（非 Agent 进程内调用），天然避免了 OpenClaw 的权限提升问题
- ⚠️ 应确认：PlanAgent 是否可能通过调用 L3 间接修改 L6 配置或 allowlist？

### 3.2 沙箱与工具策略的分层

**OpenClaw 三层控制：**

```
第1层：Sandbox（决定工具在哪运行）
  mode = off | non-main | all

第2层：Tool Policy（决定哪些工具可用）
  tools.allow / tools.deny（deny 总是赢）
  tools.sandbox.tools.*（仅沙箱模式下生效）

第3层：Elevated（exec 专用逃逸）
  仅在沙箱启用时可逃逸到 gateway/node
  需要显式的 elevated 权限和 sender allowlist
```

**规则优先级：**
```
deny > allow > 未定义（默认 deny）
```

**工具分组（group:*）：**
```
group:runtime  → exec, process, code_execution
group:fs       → read, write, edit, apply_patch
group:web      → web_search, web_fetch
group:sessions → sessions_list, sessions_history, sessions_send, sessions_spawn
...
```

**对我们的启示：**
- `deny > allow` 与我们 danger_level 的 `denied` 一致
- 工具分组概念我们尚未设计——可在 Skills Registry 中实现
- OpenClaw 的 `tools.sandbox.tools.*`（沙箱内进一步限制）是我们的设计空白

### 3.3 Exec Approvals 流程

```
1. Agent 调用 exec(host=gateway, cmd="rm file")
2. 如果 approvals 要求 → 工具立即返回 status: "approval-pending"
3. Gateway 发送系统事件到用户界面
4. 用户批准/拒绝/超时
5. 批准 → 命令执行 → "Exec finished"
6. 拒绝 → "Exec denied"
7. 超时 → 自动拒绝
```

**exec-approvals.json 设计：**
```json
{
  "commands": {
    "git push": { "allowed": true, "lastUsedAt": 1715760000 },
    "rm -rf": { "allowed": false }
  }
}
```

**对我们的启示：**
- OpenClaw 的 approvals 是命令级别的持久化批准
- 我们的确认流程通过 pending_confirms 管理，是 Session 级别的（类似 OpenCode 的 `always`）
- 可以考虑增加持久化批准选项（需用户 UI 管理）

---

## 四、MCP 集成模式

### 4.1 hermes-agent 的 MCP 工具注册

**工具命名规范：**
```python
def _sanitize_name(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]", "_", name)

tool_name = f"mcp_{sanitize_name(server_name)}_{sanitize_name(tool.name)}"
```

**动态工具发现与刷新：**
```python
class MCPServerTool:
    _registered_tool_names: Set[str]  # 已注册的工具名
    _refresh_lock: asyncio.Lock       # 防止并发刷新

    async def _discover_tools(self):
        """tools/list → 注册新工具"""
        tools_result = await self.session.list_tools()
        self._tools = tools_result.tools

    async def refresh_tools(self):
        """处理 tools/list_changed 通知"""
        async with self._refresh_lock:
            # 1. 获取新工具列表
            # 2. 只移除不再存在的工具（避免活跃 tool_call 引用失效）
            # 3. 原地更新未变化的工具
            # 4. 注册新工具
            # 5. 日志记录变更
```

**MCP 工具 → FunctionTool 适配：**
```python
for tool in mcp_tools:
    async def tool_fn(**kwargs):
        return await session.call_tool(tool.name, arguments=kwargs)

    agent_tools.append(FunctionTool(
        name=f"mcp_{server}_{tool.name}",
        description=tool.description,
        fn=tool_fn,
    ))
```

**对我们的启示：**
- ✅ 我们的 `{server}.{tool}` 命名策略与 hermes-agent 完全一致
- ✅ 我们的 `ToolRegistry` + `DISCOVERY_EVENT` 变更通知与 `refresh_tools()` 等价
- ✅ hermes-agent 的锁保护（防止并发刷新）我们应在实现中采纳
- hermes-agent 的原地更新策略（避免活跃引用失效）值得注意

### 4.2 MCP Python SDK 的 Client 模式

```python
# 连接
async with stdio_client(server_params) as (read, write):
    async with ClientSession(read, write) as session:
        await session.initialize()
        
        # 发现工具
        tools = await session.list_tools()
        
        # 调用工具
        result = await session.call_tool("tool-name", arguments={"arg": "val"})
```

**传输层选择：**
- `stdio_client`：子进程 stdin/stdout JSON-RPC
- `sse_client`：Server-Sent Events（HTTP）
- `streamable_http_client`：Streamable HTTP

**对我们的启示：**
- 我们的 MCP Backend 设计应首选 `stdio_client`（子进程管理简单）
- 传输层选择应通过 L6 配置控制
- ClientSession 的生命周期由 MCPClientManager 管理（连接池 + 重连）

### 4.3 ContextForge 的联邦注册表

**设计理念：**
```
任何 MCP Server + REST API + gRPC Service
  → 统一注册表（Tools + Resources + Prompts）
  → 单一端点暴露
  → 集中治理（rate limiting、auth、observability）
```

**对我们的启示：**
- ContextForge 证明"联邦工具注册表"是可工程化的
- 我们的 ToolRegistry 目前只覆盖 L3 本地，未来可扩展为联邦模式
- gRPC→MCP 转换的概念暗示我们的 MCP Backend 未来可代理任意后端

---

## 五、对 L3 设计的改进汇总

### 5.1 已应用的改进（写入 `架构设计.md §3`）

| 改进项 | 来源 | 应用位置 | 内容 |
|--------|------|---------|------|
| **预滤 + denied 级别** | OpenCode deny action | §3.5.1 ToolDef + §3.5.5 | `danger_level` 扩展为 denied/none/low/medium/high。denied 从 ToolRegistry 预滤，不发给 LLM |
| **Doom Loop 检测位置** | OpenCode `session/processor.ts` (L2) | §3.8.4 | 确认应在 PlanAgent 侧（L2）实现，不在 L3（详见报告） |
| **L3 会话状态** | 设计原则修正 | §3.1 | L3 有易失的 agent 上下文状态（读集、版本号），通过 TTL 自动清理 |
| **读集 Agent 粒度** | 用户纠正 | §3.10.5 | 按 agent_id 而非 plan_id 存读集——PlanAgent 下属子Agent 各有独立读集 |
| **Active Push 移除** | 过早优化判断 | — | 删除被动标记已足够，主动推送在当前架构下无法真实工作 |
| **ActionRouter 状态机移除** | 过度抽象判断 | §3.4.4 | 六状态图简化为 if/elif/else 序列描述 |

### 5.2 留待实现阶段的设计决策

| 决策点 | OpenCode/OpenClaw 参考 | 我们的策略 |
|--------|----------------------|-----------|
| 持久化批准（类似 OpenCode always） | OpenCode "always" 仅 Session 有效 | 初始实现跟随，不做持久化 |
| 工具分组（类似 OpenClaw group:*） | OpenClaw group:runtime / group:fs | 通过 Skills Registry 间接实现 |
| 沙箱内工具进一步限制 | OpenClaw tools.sandbox.tools.* | 可在 L6 配置中通过 sandbox_mode 字段覆盖 danger_level |
| 敏感资源硬保护 | OpenCode .env/SSH key 检测 | 实现阶段在 SafetyInterceptor 添加 |
| 联邦工具注册表 | ContextForge | 远期考虑，当前单机 ToolRegistry 足够 |

---

## 六、关键设计教训

### 6.1 OpenClaw 的 Gateway 权限问题（Issue #27259）

**问题：** Gateway daemon 是单体进程，agent 可以修改自己的 exec allowlist。

**教训：** 执行层和控制层必须在进程级别隔离。

**我们的规避：** L3 是独立服务（单进程模式下是独立 Python module，多进程模式下是独立进程），L2 Agent 无法直接访问 L3 的安全配置。L6 配置由配置中心管理，Agent 无权写入。

### 6.2 OpenCode 的权限系统迭代

**教训：** 权限模型需要两版迭代才能找到正确抽象。

**我们的情况：** 我们的 `danger_level` + `ToolRegistry` + `pending_confirms` 是一次到位的设计，但应预留扩展空间：
- 支持 per-user danger_level 覆盖
- 支持运行时规则热加载（通过 L6）

### 6.3 exec 工具的本质性不安全

**OpenClaw 文档原话：**
> "Disabling filesystem tools such as write, edit, or apply_patch does not make exec read-only."

**教训：** 任何形式的自由代码执行（Shell/Python）都无法通过工具级别限制来实现完全安全。

**我们的应对（§3.8.5）：**
1. 自由模式默认关闭
2. 开启时强制 Docker 沙箱
3. Shell + Python 自由模式不可同时开启
4. 所有自由模式命令 danger_level="high"

### 6.4 MCP 工具命名与并发

**hermes-agent 的设计要点：**
1. 工具名包含 server 前缀避免冲突
2. `asyncio.Lock` 保护刷新过程
3. 原地更新而非清空重建（避免活跃引用失效）

**我们的实现注意：**
- ToolRegistry 的变更通知应在锁内完成
- MCPClientManager 的连接池需要处理并发重连

### 6.5 并发资源冲突：OpenCode/OpenClaw 回避的问题

**核心发现：** OpenCode 和 OpenClaw **没有**"同一会话内两个子 Agent 并行修改共享文件"的场景——它们通过架构设计回避了这个问题。

| 架构 | 策略 | 代价 |
|:---|:---|:---|
| OpenCode | 单 Agent Loop 严格串行执行 | 牺牲并行吞吐 |
| OpenClaw | 沙箱隔离文件系统 + Session Lane 保证单一 writer | 牺牲跨任务文件共享 |
| **我们的架构** | INDEPENDENT 关系 spawn 并行 PlanAgent → **主动创造了这个问题** | 需要 L3 资源锁 + 读集检查来补救 |

**我们的应对（见 `架构设计.md §3.10-3.11`）：**

```
第 0 层: L3 资源锁 → 保证文件不被物理写坏
第 1 层: L3 版本号 + 前提条件 → 单文件读写一致性
第 2 层: L3 懒累积读集 + 写前检查 → 跨文件快照一致性
       (按 agent_id 粒度——PlanAgent 及下属子Agent 各有独立读集。
        L3 自动记账，Agent 无需预声明文件。)
       PlanAgent 收到 snapshot_stale → 自动重新读取 + 重新规划
```

**Doom Loop 检测的位置（重要区分）：** OpenCode 的 `doom_loop` 检测在 `session/processor.ts`（L2 会话层），不在工具执行层。检测点位于"LLM 推理产出 tool calls"和"派遣到工具执行"之间——工具执行层只看到独立调用，不知道是否来自同一个 LLM 循环。因此我们的 Doom Loop 检测应放在 PlanAgent 侧（L2），不在 L3。详见 `架构设计.md §3.8.4`。

**设计取舍：** 并行执行有代价——当 IA 判错（INDEPENDENT 本应是 SEQUENTIAL）且两个 PlanAgent 操作了语义关联的共享数据，L3 保证文件系统不腐败，但不保证语义一致性。这是刻意选择，不是设计缺陷。

---

## 七、参考资源

### 开源仓库

| 项目 | 仓库 |
|------|------|
| OpenCode | https://github.com/anomalyco/opencode |
| OpenClaw | https://github.com/openclaw/openclaw |
| hermes-agent | https://github.com/NousResearch/hermes-agent |
| MCP Python SDK | https://github.com/modelcontextprotocol/python-sdk |
| ContextForge | https://github.com/IBM/mcp-context-forge |

### 文档参考

| 文档 | 链接 |
|------|------|
| OpenCode Book - Permission System | https://www.opencodebook.xyz/en/chapter_09_permission_control_system/ |
| OpenCode Book - Tool System | https://deepwiki.com/opencode-ai/opencode/6-tool-system |
| OpenClaw - exec tool docs | https://docs.openclaw.ai/tools/exec |
| OpenClaw - Sandbox vs Tool Policy | https://documentation.openclaw.ai/gateway/sandbox-vs-tool-policy-vs-elevated |
| OpenClaw - Architecture Part 5 | https://openclawunboxed.com/p/openclaw-architecture-part-5-tools |
| MCP Client Guide | https://modelcontextprotocol.info/docs/quickstart/client/ |
| MCP Python SDK Docs | https://anish-natekar.github.io/mcp_docs/client-guide.html |

### Issue 参考

| Issue | 内容 |
|-------|------|
| OpenCode PR #6319 | Permission 系统重写 |
| OpenClaw Issue #27259 | Gateway 进程拆分提案 |
