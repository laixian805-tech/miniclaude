# MiniClaudeCode Architecture

## 概览

```
CLI (Typer + Rich)
    │
    ▼
AgentLoop (observe → plan → act → update)
    │
    ├─► LLMBackend (AnthropicAdapter / OpenAIAdapter)
    │       ├─ retry (exponential backoff + jitter)
    │       └─ cache (prompt cache management)
    │
    ├─► ToolSystem
    │       ├─ Registry (tool defs + lazy activation)
    │       ├─ Executor (PURE concurrent / MUTATING serial / EXTERNAL sandboxed)
    │       └─ Validator (read-before-edit + mtime/size/hash)
    │
    ├─► ContextEngine
    │       ├─ Compressor (4 levels: 50/70/85/95)
    │       ├─ Retriever (BM25 file search)
    │       ├─ Prefetcher (file tree + git status)
    │       └─ Freshness (stale file detection)
    │
    ├─► MemorySystem
    │       ├─ Store (JSON dual-write)
    │       └─ Producers (5: modified_files, actions, constraints, patterns, errors)
    │
    └─► PermissionSystem
            ├─ Modes (5: read-only, safe-edit, dev, dangerous, custom)
            ├─ Policy (4-layer: mode → danger patterns → validator → audit)
            ├─ Sandbox (process / docker isolation)
            └─ Audit (JSONL logging)
```

## 数据流

1. User invokes `mcc "task description"`
2. Config loaded → LLM backend chosen → Tool registry populated
3. AgentLoop starts: builds system prompt from 8 segments
4. Each step:
   a. System prompt + history + active tool defs → LLM
   b. LLM returns text (streamed to user) + optional tool_calls
   c. Permission policy filters tool_calls
   d. Edit validator checks read-before-edit
   e. Executor dispatches by side_effect: pure concurrent, mutating serial, external sandboxed
   f. Results recorded in state, memory producers updated
   g. Context compressor checks if threshold exceeded
5. Loop ends on task_done / max_steps / cost_limit / user_interrupt

## 关键设计点

- **SideEffect 分级**: PURE/MUTATING/EXTERNAL 决定执行策略
- **工具延迟激活**: 前 5 轮仅 read 组, 省 ~5K tokens/轮
- **Prompt Cache**: 前 3 段 system prompt 标记 ephemeral, 缓存段 cost 降低 90%
- **4 级压缩**: 50/70/85/95 预算阈值自动触发
- **4 层权限**: 模式 → 危险正则 → read-before-edit → 审计
