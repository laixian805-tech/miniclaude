"""5 种权限模式."""

from enum import Enum

from ..tools.base import SideEffect


class PermissionMode(str, Enum):
    """权限模式."""

    READ_ONLY = "read-only"    # 仅 PURE 工具
    SAFE_EDIT = "safe-edit"    # PURE + MUTATING (write 需确认)
    DEV = "dev"                # 全部工具, shell 需确认
    DANGEROUS = "dangerous"    # 全部工具免确认
    CUSTOM = "custom"          # 用户自定义规则


# 每种模式允许的 side_effect
MODE_ALLOWED_EFFECTS: dict[PermissionMode, set[SideEffect]] = {
    PermissionMode.READ_ONLY: {SideEffect.PURE},
    PermissionMode.SAFE_EDIT: {SideEffect.PURE, SideEffect.MUTATING},
    PermissionMode.DEV: {SideEffect.PURE, SideEffect.MUTATING, SideEffect.EXTERNAL},
    PermissionMode.DANGEROUS: {SideEffect.PURE, SideEffect.MUTATING, SideEffect.EXTERNAL},
    PermissionMode.CUSTOM: {SideEffect.PURE, SideEffect.MUTATING, SideEffect.EXTERNAL},
}


def can_use_tool(mode: PermissionMode, side_effect: SideEffect) -> bool:
    """检查当前模式是否允许某副作用级别的工具."""
    return side_effect in MODE_ALLOWED_EFFECTS.get(mode, set())
