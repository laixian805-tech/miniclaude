"""规划器 — system prompt 构建 + LLM 响应解析."""

from dataclasses import dataclass, field

from ..config import Config
from ..tools.registry import ToolRegistry
from .state import TaskState, ToolCall


# ── System Prompt 8 段模板 ──

ROLE_PROMPT = """\
You are MiniClaudeCode, a lightweight coding agent CLI.
You help users with software engineering tasks: reading, editing, searching code,
running shell commands, and managing git repositories.

Work step by step. Before editing files, read them first.
After completing the task, output a brief summary and do NOT call more tools."""

TOOLS_BRIEF = """\
## Available Tool Groups
- **read**: read_file, list_dir, search_content, glob_match, web_search (no side effects)
- **edit**: write_file, apply_patch (modifies files)
- **shell**: bash_exec (runs commands)
- **git**: git_status, git_diff, git_commit, git_branch
- **meta**: task, memory"""

PERMISSIONS_PROMPT = """\
## Permissions
- PURE tools (read) run automatically
- MUTATING tools (edit) require prior read verification
- EXTERNAL tools (shell, git) may require user confirmation
- Dangerous commands are blocked"""

# 前 3 段名称 — 标记为 ephemeral cache
CACHEABLE_SEGMENTS = ("role", "tools_brief", "permissions")


@dataclass
class SystemPromptSegments:
    """结构化的 System Prompt，支持分段缓存标记."""

    segments: list[tuple[str, str]] = field(default_factory=list)
    # [(name, content), ...]  — name 用于判断是否 cacheable

    def add(self, name: str, content: str) -> None:
        self.segments.append((name, content))

    def assemble(self) -> str:
        """拼接为纯文本 (给 OpenAI / 无缓存场景)."""
        return "\n\n".join(content for _, content in self.segments)

    @property
    def cacheable_names(self) -> set[str]:
        """返回前 3 个 cacheable 段的名称集合 (用于 Anthropic ephemeral cache 标记)."""
        return {name for name, _ in self.segments[:3]}


def build_system_prompt(
    config: Config,
    state: TaskState,
    registry: ToolRegistry,
    memory_context: str = "",
) -> SystemPromptSegments:
    """构建结构化的 system prompt (8 段).

    返回 SystemPromptSegments，支持 Anthropic 分段缓存标记.
    """
    segments = SystemPromptSegments()

    # Segment 1: role (cacheable)
    segments.add("role", ROLE_PROMPT)

    # Segment 2: tools_brief (cacheable)
    segments.add("tools_brief", TOOLS_BRIEF)

    # Segment 3: permissions (cacheable)
    segments.add("permissions", PERMISSIONS_PROMPT)

    # Segment 4: project_rules
    project_rules = _build_project_rules(state, registry)
    if project_rules:
        segments.add("project_rules", f"## Project Context\n{project_rules}")

    # Segment 5: memory
    mem_ctx = memory_context or _build_memory_context(state)
    if mem_ctx:
        segments.add("memory", f"## Memory\n{mem_ctx}")

    # Segment 6: task_context — task is delivered via user message, skip here

    # Segment 7: active_tool_schemas (dynamic)
    schemas = registry.get_active_schemas(state.active_tool_groups)
    if schemas:
        segments.add("tool_schemas", schemas)

    # Segment 8: conversation (由 loop 添加，此处预留)
    # conversation history 在 loop 中作为 messages 参数传递

    return segments


def _build_project_rules(state: TaskState, registry: ToolRegistry) -> str:
    """构建项目规则上下文."""
    lines: list[str] = []
    if state.read_files:
        lines.append(f"Files read this session: {len(state.read_files)}")
    if state.confirmed_dangers:
        lines.append(f"Dangerous commands confirmed this session: {len(state.confirmed_dangers)}")
    return "\n".join(lines)


def _build_memory_context(state: TaskState) -> str:
    """构建记忆上下文."""
    return ""


def parse_tool_calls(response_text: str) -> list[ToolCall]:
    """从 LLM 响应文本中提取 tool calls (fallback parser)."""
    # 主要解析由各 adapter 处理; 此处为 fallback
    return []


def extract_stop_reason(response_stop_reason: str | None) -> str | None:
    """将 LLM 返回的 stop_reason 映射到内部 StopReason."""
    if response_stop_reason in ("end_turn", "stop_sequence"):
        return "task_done"
    if response_stop_reason == "max_tokens":
        return "max_steps"
    return None
