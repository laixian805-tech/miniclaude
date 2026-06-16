"""4 层权限决策引擎."""

from dataclasses import dataclass, field
from enum import Enum

from ..config import Config
from ..core.state import TaskState, ToolCall, ToolResult
from ..tools.base import SideEffect
from ..tools.registry import ToolRegistry
from ..tools.shell.danger_patterns import scan_command
from .modes import PermissionMode, can_use_tool


class Decision(str, Enum):
    ALLOW = "allow"
    DENY = "deny"
    ASK_USER = "ask_user"


@dataclass
class DeniedToolCall:
    """被拒绝的工具调用."""

    call: ToolCall
    reason: str

    def to_denied_result(self) -> ToolResult:
        return ToolResult(
            tool_call_id=self.call.id,
            name=self.call.name,
            success=False,
            error=f"Permission denied: {self.reason}",
        )


@dataclass
class NeedsConfirmCall:
    """需要用户确认的工具调用."""

    call: ToolCall
    reason: str
    dangers: list[object] = field(default_factory=list)

    def to_denied_result(self) -> ToolResult:
        return ToolResult(
            tool_call_id=self.call.id,
            name=self.call.name,
            success=False,
            error=f"User declined: {self.reason}",
        )


class PermissionPolicy:
    """4 层权限决策引擎.

    支持通过 ToolRegistry 获取真实的 SideEffect (如果注入),
    避免工具名硬编码推断.
    """

    # Layer 1: 5 种权限模式
    # Layer 2: 18 条危险命令正则
    # Layer 3: read-before-edit (由 EditValidator 处理)
    # Layer 4: 审计日志 (由 AuditLogger 处理)

    def __init__(self, registry: ToolRegistry | None = None) -> None:
        self._registry = registry

    def filter_calls(
        self,
        calls: list[ToolCall],
        config: Config,
        state: TaskState,
    ) -> tuple[list[ToolCall], list[DeniedToolCall], list[NeedsConfirmCall]]:
        """过滤工具调用 — 返回 (允许列表, 拒绝列表, 需确认列表)."""
        permitted: list[ToolCall] = []
        denied: list[DeniedToolCall] = []
        needs_confirm: list[NeedsConfirmCall] = []

        for call in calls:
            decision, dangers = self._decide(call, config, state)
            if decision == Decision.ALLOW:
                permitted.append(call)
            elif decision == Decision.DENY:
                denied.append(DeniedToolCall(
                    call, f"Not allowed in {config.permission_mode.value} mode"
                ))
            elif decision == Decision.ASK_USER:
                needs_confirm.append(NeedsConfirmCall(
                    call, "Requires user confirmation", dangers,
                ))

        return permitted, denied, needs_confirm

    def _decide(self, call: ToolCall, config: Config, state: TaskState) -> tuple[Decision, list[object]]:
        """单个工具调用的权限决策 — 返回 (决策, 危险项列表)."""
        dangers: list[object] = []
        # 优先从 ToolRegistry 获取真实 side_effect, 回退到硬编码推断
        side_effect = self._get_side_effect(call.name)

        # Layer 1: Mode check
        if not can_use_tool(config.permission_mode, side_effect):
            return Decision.DENY, dangers

        # Layer 2: Danger pattern check (for shell commands)
        if call.name == "bash_exec":
            command = str(call.arguments.get("command", ""))
            dangers = scan_command(command)
            if dangers:
                criticals = [d for d in dangers if d.severity == "critical"]
                if criticals:
                    return Decision.DENY, dangers
                # High severity: ask user
                if any(d.severity == "high" for d in dangers):
                    return Decision.ASK_USER, dangers

        return Decision.ALLOW, dangers

    def _get_side_effect(self, name: str) -> SideEffect:
        """从 ToolRegistry 获取真实 side_effect，回退到硬编码推断."""
        if self._registry:
            td = self._registry.get_def(name)
            if td is not None:
                return td.side_effect
        return self._infer_side_effect(name)

    @staticmethod
    def _infer_side_effect(name: str) -> SideEffect:
        """从工具名推断副作用级别 (fallback, 当 ToolRegistry 不可用时)."""
        pure_tools = {
            "read_file", "list_dir", "search_content", "glob_match",
            "web_search",  # read-only external search
        }
        mutating_tools = {"write_file", "apply_patch"}
        meta_tools = {"task", "memory"}  # side-effect-free meta operations
        if name in pure_tools or name in meta_tools:
            return SideEffect.PURE
        if name in mutating_tools:
            return SideEffect.MUTATING
        # git tools are EXTERNAL but generally safe
        if name.startswith("git_"):
            return SideEffect.EXTERNAL
        return SideEffect.EXTERNAL
