"""Tool 基类 + SideEffect 枚举 + ToolProvider 协议."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from ..core.state import ToolCall, ToolResult


class SideEffect(str, Enum):
    """工具副作用分级."""

    PURE = "pure"          # 无副作用，可并发执行
    MUTATING = "mutating"  # 修改文件系统，需串行 + 锁
    EXTERNAL = "external"  # 执行外部命令，需 sandbox + confirm


class ToolGroup(str, Enum):
    """工具分组 (用于延迟激活)."""

    READ = "read"
    EDIT = "edit"
    SHELL = "shell"
    GIT = "git"
    META = "meta"


@dataclass
class ToolDef:
    """工具定义 (向 LLM 暴露)."""

    name: str
    description: str
    parameters: dict[str, Any]      # JSON Schema properties
    required: list[str] = field(default_factory=list)
    group: ToolGroup = ToolGroup.READ
    side_effect: SideEffect = SideEffect.PURE
    activation_round: int = 0       # 0 = 始终激活, N = 第 N 轮后激活
    needs_confirm: bool = False     # 执行前是否需要用户确认

    @property
    def schema(self) -> dict[str, Any]:
        """生成 JSON Schema."""
        return {
            "type": "object",
            "properties": self.parameters,
            "required": self.required,
        }


class Tool(ABC):
    """工具基类."""

    def __init__(self, definition: ToolDef) -> None:
        self.defn = definition

    @property
    def name(self) -> str:
        return self.defn.name

    @property
    def side_effect(self) -> SideEffect:
        return self.defn.side_effect

    @abstractmethod
    async def execute(self, call: ToolCall) -> ToolResult:
        """执行工具调用."""
        ...
