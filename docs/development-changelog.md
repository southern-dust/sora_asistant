# Development Changelog — Sora Assistant MVP

## Iteration 1 (2026-05-23) — Common + L0

### Completed
- ✅ **Common types module** (`src/common/`): SessionKey (6-field, frozen, to_path/to_key), enums (AgentType, AgentStatus, TaskStatus, TaskType, L0-L4 ErrorCodes), base models (AgentNode, MemoryFragment, StandardMessage, SendResult, Target, MessageContent)
- ✅ **L0 Registry** (`src/l0_base/`): In-memory AgentNode tree with register/unregister/status/query/persist
  - register_agent: depth limit (v1=1, SUB→SUB denied), workspace_path computation, parent tracking
  - unregister_agent: cascade deletion (recursive children cleanup)
  - update_agent_status: three-state machine (ACTIVE ↔ PAUSED → TERMINATED [terminal])
  - queries: get_parent, get_session_key, get_root_plan_agent, get_workspace_path, list_active_sessions, get_session_agents
  - replace_parent: AMEND override parent replacement
  - snapshot persistence: JSON format, atomic .tmp→rename, debounce 500ms, load with _session_key_from_key()
- ✅ **Detailed design**: `docs/design/detailed/L0.detailed.md`
- ✅ **Tests**: 56 passing (26 common + 30 L0)

### Test results
```
tests/test_common.py ............... 26 passed
tests/test_l0_base.py .............. 30 passed
============================== 56 passed in 0.84s ==============================
```

### Next up: L6 Configuration Center

## Iteration 2 (2026-05-23) — L6 Configuration Center

### Completed
- ✅ **Config models** (`src/l6_config/models.py`): 25+ dataclasses covering all config sections (adapters, session, concurrency, llm, rules, executor, dreaming, embedding, search, scheduler, skills, task_regret, defaults, sharing)
- ✅ **Config loader** (`src/l6_config/loader.py`): YAML + env var substitution (`${VAR}`), schema validation (danger levels, adapter names, required fields, task type alignment), strict error on missing env vars
- ✅ **Detailed design**: `docs/design/detailed/L6.detailed.md`
- ✅ **Tests**: 17 passing

### Test results
```
tests/test_l6_config.py ................ 17 passed
================================= 73 passed total ==================================
```

### Next up: L4 Memory Management

## Iteration 3 (2026-05-23) — L4 Memory Management

### Completed
- ✅ **MemoryService** (`src/l4_memory/service.py`): M0 short-term (FIFO deque, cap=20), M1 dream summaries, M2 long-term facts + user preferences, M3 deferred
- ✅ **Data types**: AuditEntry, EntityMention, DreamSummary, ExtractedFact, DreamContext
- ✅ **APIs**: save_short_term, get_working_memory, search_long_term (keyword), write_audit_log, get/set_user_preference, get_dream_context
- ✅ **Detailed design**: `docs/design/detailed/L4.detailed.md`
- ✅ **Tests**: 19 passing

### Test results
```
tests/test_l4_memory.py ................ 19 passed
================================= 92 passed total ==================================
```

### Next up: L3 Execution Engine

## Iteration 4 (2026-05-23) — L3 Execution Engine

### Completed
- ✅ **ToolRegistry** (`src/l3_executor/registry.py`): 11 built-in shell tools (file_read_with_hash, file_edit, file_write, file_append, grep_search, glob_list, file_delete, file_move, mkdir, file_stat, tree_list), danger level lookup, provider format conversion
- ✅ **SafetyInterceptor**: tool validation, danger level checks, workspace path validation, confirmation token expiry
- ✅ **Shell backend** (`src/l3_executor/shell_backend.py`): all 11 tools implemented with workspace isolation, path traversal protection
- ✅ **ExecutionEngine** (`src/l3_executor/engine.py`): full execute pipeline (L0 agent status → workspace path → safety → danger level → dispatch), HITL confirmation flow with ConfirmationToken
- ✅ **Data types**: ActionRequest, ActionResult, ConfirmInfo, ConfirmationToken, ExecutionAudit, FilePrecondition, FileReadResult, ToolDef
- ✅ **Detailed design**: `docs/design/detailed/L3.detailed.md`
- ✅ **Tests**: 37 passing

### Test results
```
tests/test_l3_executor.py ................ 37 passed
================================= 129 passed total ==================================
```

### Next up: L2 Agent Orchestration

## Iteration 5 (2026-05-23) — L2 Agent Orchestration Central

### Completed
- ✅ **Data types** (`src/l2_orchestrator/types.py`): RelationType (9 kinds), ConfirmType/Source/Status, PendingConfirm, IAContext (9 modules), IAHints, IAOutput, Task/PausedTask, SessionState (6 states), RegretLevel
- ✅ **RuleBasedIA** (`src/l2_orchestrator/main_agent.py`): keyword-driven intent analysis — CancelMatcher, ConfirmMatcher, classification priority (RESUME > CONFIRM > PAUSE > CANCEL > INDEPENDENT)
- ✅ **MainAgent**: session state machine (IDLE↔WAITING_SUBTASK↔WAITING_CONFIRM), task lifecycle (spawn/pause/resume/cancel), pending_confirms sliding window, regret-level gating (has_side_effects + regret_level + quick_cancel_mode)
- ✅ **Detailed design**: `docs/design/detailed/L2.detailed.md`
- ✅ **Tests**: 31 passing

### Test results
```
tests/test_l2_orchestrator.py ................ 31 passed
================================= 160 passed total ==================================
```

### Next up: L1 Multi-Channel Gateway

## Iteration 6 (2026-05-23) — L1 Multi-Channel Gateway

### Completed
- ✅ **BaseAdapter** (`src/l1_gateway/adapter.py`): abstract adapter with build_session_key, send_message, _normalize
- ✅ **TelegramAdapter**: normalize_direct_message, normalize_group_message (stubbed — no real SDK)
- ✅ **DiscordAdapter**: normalize_dm, normalize_channel_message (stubbed)
- ✅ **SessionKey construction**: 6-field key from StandardMessage + role_id, correct user_id=None for group chats
- ✅ **Detailed design**: `docs/design/detailed/L1.detailed.md`
- ✅ **Tests**: 17 passing

### Test results
```
tests/test_l1_gateway.py ................ 17 passed
================================= 177 passed total ==================================
```

### Next up: L5 Scheduled Task Scheduler

## Iteration 7 (2026-05-23) — L5 Scheduled Task Scheduler + MVP COMPLETE

### Completed
- ✅ **ScheduledTaskTrigger** (`src/l5_scheduler/manager.py`): to_standard_message() mapping, source="scheduled", UUID trace_id
- ✅ **Target filtering**: `*` / `user:<id>` / `session:<key>` / `session/<key>` / `role:<id>` syntax
- ✅ **SchedulerManager**: schedule registration, fan-out with target filtering, max_fan_out cap, enable/disable
- ✅ **Detailed design**: `docs/design/detailed/L5.detailed.md`
- ✅ **Tests**: 22 passing

### MVP COMPLETE 🎉
```
tests/test_common.py ............... 26 passed
tests/test_l0_base.py .............. 30 passed
tests/test_l6_config.py ............ 17 passed
tests/test_l4_memory.py ............ 19 passed
tests/test_l3_executor.py .......... 37 passed
tests/test_l2_orchestrator.py ...... 31 passed
tests/test_l1_gateway.py ........... 17 passed
tests/test_l5_scheduler.py ......... 22 passed
================================= 199 passed total ==================================
```

### Final module summary

| Module | Source | Tests | Status |
|--------|--------|-------|--------|
| Common | `src/common/` | 26 | ✅ |
| L0 Registry | `src/l0_base/` | 30 | ✅ |
| L6 Config | `src/l6_config/` | 17 | ✅ |
| L4 Memory | `src/l4_memory/` | 19 | ✅ |
| L3 Executor | `src/l3_executor/` | 37 | ✅ |
| L2 Orchestrator | `src/l2_orchestrator/` | 31 | ✅ |
| L1 Gateway | `src/l1_gateway/` | 17 | ✅ |
| L5 Scheduler | `src/l5_scheduler/` | 22 | ✅ |
| **Total** | **8 modules** | **199** | ✅ |
