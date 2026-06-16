# MiniClaudeCode

轻量级本地 Coding Agent CLI，参考 Claude Code 思路自研实现。统一接入 Anthropic / OpenAI 兼容后端，聚焦长程任务稳定执行。

## 快速开始

### 1. 安装

```powershell
# 克隆项目后进入目录
cd miniclaudecode

# 安装（推荐用 uv，也可用 pip）
uv pip install -e ".[dev]"
# 或
pip install -e ".[dev]"
```

### 2. 配置 API Key

**方式 A：`.env` 文件（推荐）**

```powershell
# 复制示例文件
cp .env.example .env

# 编辑 .env，填入你的 API key
notepad .env
```

`.env` 内容：

```ini
MCC_LLM_PROVIDER=anthropic
MCC_LLM_MODEL=deepseek-v4-pro
MCC_LLM_API_KEY=sk-你的key
MCC_LLM_BASE_URL=https://api.deepseek.com/anthropic
MCC_PERMISSION_MODE=dev
MCC_MAX_STEPS=50
```

> `.env` 文件已在 `.gitignore` 中，不会被提交到 git，不会泄露。

**方式 B：环境变量**

```powershell
# DeepSeek (Anthropic 兼容端点)
$env:MCC_LLM_PROVIDER = "anthropic"
$env:MCC_LLM_MODEL = "deepseek-v4-pro"
$env:MCC_LLM_API_KEY = "sk-你的key"
$env:MCC_LLM_BASE_URL = "https://api.deepseek.com/anthropic"

# Anthropic 官方
$env:ANTHROPIC_API_KEY = "sk-ant-..."

# OpenAI 官方 / 任意兼容 API
$env:OPENAI_API_KEY = "sk-..."
$env:MCC_LLM_PROVIDER = "openai"
$env:MCC_LLM_BASE_URL = "https://api.openai.com/v1"   # 或其他兼容端点
```

**方式 C：本地模型（Ollama / vLLM）**

```powershell
$env:MCC_LLM_PROVIDER = "openai"
$env:MCC_LLM_MODEL = "qwen2.5:7b"
$env:MCC_LLM_API_KEY = "ollama"                        # Ollama 不需要真实 key
$env:MCC_LLM_BASE_URL = "http://localhost:11434/v1"
```

### 3. 运行

```powershell
# 读取并分析文件
mcc "读取 hello.py，告诉我它做了什么"

# 修复 bug
mcc "修复 app.py 里的类型错误"

# 查看可用工具
mcc tools

# 查看版本
mcc version
```

---

## 使用指南

### 基本用法

```powershell
mcc [OPTIONS] "你的任务描述"
```

### 命令行参数

| 参数 | 说明 | 示例 |
|------|------|------|
| `--model`, `-m` | 指定模型 | `--model deepseek-chat` |
| `--provider`, `-p` | LLM 提供商 | `--provider openai` |
| `--max-steps` | 最大 Agent 步数 | `--max-steps 30` |
| `--mode` | 权限模式 | `--mode read-only` |
| `--project`, `-C` | 指定工作区根目录 | `-C D:\repo\app` |
| `--allow-path` | 允许访问工作区外目录，可重复传入 | `--allow-path D:\shared` |
| `--db-path` | 指定 SQLite 记忆数据库路径 | `--db-path .mcc\db\memory.db` |
| `--task-id` | 指定持久化任务 ID | `--task-id fix-login-001` |
| `--resume` | 从任务检查点恢复 | `--resume fix-login-001` |
| `--mcp-config` | 指定 MCP 配置文件 | `--mcp-config mcp.json` |

### 权限模式

| 模式 | 允许的操作 | 适用场景 |
|------|-----------|---------|
| `read-only` | 仅读取文件、搜索 | 代码审查、分析 |
| `safe-edit` | 读取 + 编辑文件（需确认） | 小范围修改 |
| `dev`（默认） | 全部工具，shell 需确认 | 日常开发 |
| `dangerous` | 全部工具免确认 | 信任环境 |

```powershell
mcc --mode read-only "检查代码安全问题"
mcc --mode safe-edit "重构 utils.py"
```

### 访问工作区外文件

默认情况下，文件工具只能访问 `--project/-C` 指定的工作区。需要读取或修改外部目录时，必须显式加入白名单：

```powershell
mcc -C D:\repo\app --allow-path D:\shared "读取 D:\shared\api.md，并根据它更新项目里的客户端代码"
mcc -C D:\repo\app --allow-path D:\shared --allow-path D:\sdk "对照外部 SDK 示例修复本项目集成"
```

`read_file`、`list_dir`、`glob_match`、`search_content`、`write_file`、`apply_patch` 都会走同一个路径解析器；未加入白名单的工作区外路径会被拒绝，避免 Agent 意外读取或改写无关文件。

### 工作流程示例

```powershell
# 让 Agent 读文件、分析、修改、提交
mcc "1. 读取 src/utils.py
     2. 找到所有使用 print() 的地方
     3. 替换为 logger.info()
     4. git commit"
```

Agent 会自动：
1. `read_file` 读取 → 找到所有 `print()` 
2. `write_file` 替换为 `logger.info()`
3. `git_status` + `git_commit` 提交

---

## 支持的 API 端点

只要兼容 Anthropic Messages API 或 OpenAI Chat Completions API，都可以接入：

| 供应商 | provider | base_url |
|--------|----------|----------|
| Anthropic 官方 | `anthropic` | （默认） |
| DeepSeek | `anthropic` | `https://api.deepseek.com/anthropic` |
| OpenAI 官方 | `openai` | （默认） |
| 硅基流动 | `openai` | `https://api.siliconflow.cn/v1` |
| OpenRouter | `openai` | `https://openrouter.ai/api/v1` |
| Ollama 本地 | `openai` | `http://localhost:11434/v1` |
| vLLM 自建 | `openai` | `http://your-host:8000/v1` |

---

## 架构概览

```
CLI (Typer + Rich)
    │
    ▼
AgentLoop (observe → plan → act → update)
    │
    ├─► LLMBackend ──── Anthropic / OpenAI 适配器 + 指数退避重试 + Prompt Cache
    │
    ├─► ToolSystem ──── 14 个工具 (read/edit/shell/git/meta)
    │   │               PURE 并发 / MUTATING 串行+锁 / EXTERNAL sandbox
    │   │               read-before-edit 三重校验 (mtime/size/hash)
    │   └────────────── 工具延迟激活 (前 5 轮仅 read 组, 省 5K+ tokens/轮)
    │
    ├─► ContextEngine ─ 4 级压缩 (50/70/85/95) / BM25 检索 / 异步预取
    │
    ├─► MemorySystem ── 5 个 Producer + JSON 双写持久化
    │
    └─► Permissions ─── 5 种模式 + 18 条危险命令正则 + 审计日志
```

详细架构见 [docs/architecture.md](docs/architecture.md)。

---

## 14 个内置工具

| 分组 | 工具 | 副作用 | 激活时机 |
|------|------|--------|---------|
| **read** | `read_file` `list_dir` `search_content` `glob_match` `web_search` | PURE（无副作用） | 始终激活 |
| **edit** | `write_file` `apply_patch` | MUTATING（修改文件） | 第 5 轮起 |
| **shell** | `bash_exec` | EXTERNAL（外部命令） | 第 5 轮起 |
| **git** | `git_status` `git_diff` `git_commit` `git_branch` | EXTERNAL | 第 5 轮起 |
| **meta** | `task` `memory` | PURE/MUTATING | 始终激活 |

> **web_search 后端策略**: 优先使用 DuckDuckGo（免费，无需 key）。若网络不通，自动降级为 LLM 训练知识兜底，结果会标注 `[model training knowledge, may be outdated]`。

---

## 开发

```bash
# 运行测试
pytest

# 查看测试覆盖率
pytest --cov=src/miniclaudecode --cov-report=html
```
