"""访问策略 — 统一权限检查: 模式 + 路径 + 危险模式 + 读前编辑."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING

from miniclaudecode.filesystem.path_resolver import AccessType, PathResolver
from miniclaudecode.tools.base import SideEffect

if TYPE_CHECKING:
    from miniclaudecode.core.state import ToolCall
    from miniclaudecode.permissions.modes import PermissionMode
    from miniclaudecode.tools.registry import ToolRegistry


class AccessDecision(str, Enum):
    ALLOW = "allow"
    DENY = "deny"
    ASK_USER = "ask_user"


@dataclass
class AccessResult:
    """单次权限检查结果."""

    decision: AccessDecision
    reason: str = ""
    tool_call: object = None  # ToolCall (避免循环导入)


class AccessPolicy:
    """高层访问控制.

    四层检查:
      1. SideEffect → mode 检查 (现有 logic)
      2. 路径 → PathResolver 检查 (新增)
      3. 危险模式扫描 (现有 logic)
      4. 读前编辑验证 (现有 logic)
    """

    def __init__(
        self,
        resolver: PathResolver,
        mode: PermissionMode,
        registry: ToolRegistry | None = None,
    ) -> None:
        self._resolver = resolver
        self._mode = mode
        self._registry = registry
        # 延迟导入避免循环依赖
        from miniclaudecode.permissions.modes import MODE_ALLOWED_EFFECTS

        self._allowed_effects = MODE_ALLOWED_EFFECTS.get(mode, set())

    def check_tool(self, call: ToolCall) -> AccessResult:
        """对单次工具调用执行完整权限检查.

        Args:
            call: 待检查的工具调用

        Returns:
            AccessResult 含决策和原因
        """
        side_effect = self._get_side_effect(call)

        # Layer 1: SideEffect → mode check
        if side_effect not in self._allowed_effects:
            return AccessResult(
                decision=AccessDecision.DENY,
                reason=f"模式 {self._mode.value} 不允许 {side_effect.value} 操作",
                tool_call=call,
            )

        # Layer 2: Path check (如果有路径参数)
        path_arg = self._extract_path_arg(call)
        if path_arg is not None:
            access_type = (
                AccessType.WRITE if side_effect in (SideEffect.MUTATING,) else AccessType.READ
            )
            resolved = self._resolver.resolve(path_arg, access_type)
            if not resolved.access_granted:
                return AccessResult(
                    decision=AccessDecision.DENY,
                    reason=f"路径访问被拒绝: {resolved.deny_reason}",
                    tool_call=call,
                )

        # Layer 3 & 4: 委托给 PermissionPolicy (将在 Phase 7 通过事件总线集成)
        # 目前只做路径检查, 其余检查在现有 policy.py 中
        return AccessResult(
            decision=AccessDecision.ALLOW,
            reason="通过基本权限检查",
            tool_call=call,
        )

    @property
    def resolver(self) -> PathResolver:
        return self._resolver

    @staticmethod
    def _extract_path_arg(call: ToolCall) -> str | None:
        """从工具调用参数中提取文件路径 (如有)."""
        # ToolCall 的 arguments 是 dict
        args = getattr(call, "arguments", {})
        if not isinstance(args, dict):
            return None
        # 常见的路径参数名
        for key in ("file_path", "path", "directory", "target", "source", "dest"):
            if key in args and isinstance(args[key], str):
                return args[key]
        return None

    def _get_side_effect(self, call: ToolCall) -> SideEffect:
        """从 registry 获取真实副作用级别，缺省回退到工具名推断."""
        if self._registry:
            tool_def = self._registry.get_def(call.name)
            if tool_def is not None:
                return tool_def.side_effect

        if call.name in {"write_file", "apply_patch"}:
            return SideEffect.MUTATING
        if call.name == "bash_exec" or call.name.startswith("git_"):
            return SideEffect.EXTERNAL
        return SideEffect.PURE
