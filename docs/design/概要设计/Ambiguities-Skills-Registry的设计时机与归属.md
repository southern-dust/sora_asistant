针对 §4 Skills Registry 的设计时机与归属问题，以下是我的分析与建议：

---

### 1. Skills Registry 应该在概要设计阶段确定，还是留到详细设计？

**结论：概要设计阶段必须确定核心接口与数据模型**，具体实现细节（如解析器、缓存策略）可留到详细设计。

**理由**：  
- L2 PlanAgent 的核心职责之一是**组合 Skill 与 Tool** 来生成 LLM 提示和执行计划。如果 Skills Registry 的接口不确定，L2 的 `get_capabilities()`、`build_system_prompt()` 等关键流程就无法设计。  
- 文档 §3.6 已经将 Skill 归属 L2，这意味着 L2 的设计必须依赖一个清晰的 Skill 注册与查询机制。  
- 概要设计至少应明确：  
  - Skill 的数据结构（名称、描述、依赖的工具列表、触发条件、prompt 片段等）  
  - 注册方式（启动时扫描目录 vs. 运行时动态注册）  
  - 查询 API（例如 `get_skill(name)`、`list_skills()`、`match_skills(context)`）  

> 细节（如 YAML schema 的具体字段、正则触发条件的语法）可以在详细设计阶段细化，但整体架构和依赖关系必须在概要设计冻结。

---

### 2. Skill 的“含工具型”跨层复合体在注册表中如何表达？

**方案：Skill 注册表位于 L2，其中通过 `tool_refs` 字段引用 L3 的 ToolDef**，不内嵌工具实现。

示例数据结构（概要设计级别）：

```yaml
# some.skill.yaml
name: "code_reviewer"
description: "审查代码文件，提出改进建议"
trigger: "用户要求代码审查"
prompt: |
  你是一个代码审查专家，请按以下步骤检查：
  1. 读取目标文件
  2. 分析潜在问题
  3. 输出结构化建议
tool_refs:
  - "fs.file_read_with_hash"
  - "analyzer.static_check"
```

**L2 PlanAgent 使用流程**：  
1. 启动时加载所有 `*.skill.yaml`，构建 `SkillRegistry`（仅存储元数据及 tool 名称列表）。  
2. 调用 L3 的 `get_capabilities()` 获得 `ToolRegistry`（包含每个 ToolDef 的完整 JSON Schema）。  
3. 当某个 Skill 被激活（例如匹配用户意图），PlanAgent 从 `ToolRegistry` 中提取 `tool_refs` 对应的工具定义，注入 LLM 的 `tools` 参数。  

**为什么不需要更复杂的“复合体”表达？**  
- L3 的工具是**原子执行单元**，Skill 是**面向任务的组合 + 提示词策略**。两者解耦，L2 负责组合。  
- 若 Skill 需要“非工具型”能力（例如纯提示词引导、决策树），可直接写在 Skill 的 `prompt` 或 `workflow` 字段中，无需引入新抽象。  

> 如果需要 Skill 内部进行条件判断或调用多个工具的顺序逻辑，这属于 PlanAgent 的规划能力，不应下沉到 Skills Registry 中。Skills Registry 只声明“该 Skill 会用到哪些工具”，不定义调用顺序。

---

### 3. 启动前扫描 `*.skill.yaml` 的注册策略是否已经确认？应写入 L6 配置文档？

**策略已确认**（根据问题中“已在 §2.12 中提及”且未标记“待定”）。**建议写入 L6 配置文档**。

**理由**：  
- L6 配置中心负责管理所有**可配置的注册策略**，包括：  
  - Skill 文件的扫描路径（如 `./skills/`、`/etc/agent/skills/`）  
  - 是否允许热加载（文件变更时自动重新扫描）  
  - 冲突处理（同名 Skill 覆盖规则）  
  - 启用/禁用特定 Skill 的能力  
- L2 启动时读取 L6 的相关配置，再执行扫描注册。

**具体写入位置建议**（在 L6 配置文档中增加一节）：

```yaml
# L6 配置示例
skills:
  enabled: true
  scan_paths:
    - "./skills"
    - "/opt/agent/skills"
  auto_reload: false   # 开发环境可开，生产建议关闭
  naming_conflict: "first_one_wins"  # 或 "overwrite" / "error"
  default_skill_level: "low"   # 未声明时的默认危险等级（影响确认策略）
```

> 注意：Skill 本身没有直接的危险等级，但它引用的工具可能带有 `danger_level`。L2 PlanAgent 在生成确认请求时，应聚合所有待调用工具的最高危险等级。该逻辑已在 L2 确认流程中定义，无需重复写入 L6。

---

### 总结建议

| 问题                        | 结论                                                         |
| --------------------------- | ------------------------------------------------------------ |
| 1. Skills Registry 设计时机 | 概要设计阶段必须确定接口与核心模型，细节留详细设计           |
| 2. 跨层复合体表达方式       | L2 Skill 注册表引用 L3 Tool 名称（`tool_refs`），不内嵌实现；L2 运行时从 L3 获取完整 ToolDef |
| 3. 扫描策略是否确认及归属   | 已确认；应写入 L6 配置文档，增加 `skills` 配置节             |