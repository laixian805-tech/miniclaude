"""工具注册中心 — 统一管理内置、MCP、插件工具提供者."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from miniclaudecode.tools.base import Tool, ToolDef, ToolGroup
from miniclaudecode.tools.protocol import ToolProvider

if TYPE_CHECKING:
    from miniclaudecode.config import Config

logger = logging.getLogger(__name__)


class BuiltinToolProvider(ToolProvider):
    """内置工具的 ToolProvider 包装器 — 使内部工具与插件走同一注册协议."""

    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    @property
    def provider_id(self) -> str:
        return "builtin"

    @property
    def provider_name(self) -> str:
        return "Builtin Tools"

    def add_tool(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def list_tool_defs(self) -> list[ToolDef]:
        return [t.defn for t in self._tools.values()]

    def get_tool(self, name: str) -> Tool | None:
        return self._tools.get(name)

    async def health_check(self) -> bool:
        return True

    async def initialize(self) -> None:
        pass

    async def cleanup(self) -> None:
        pass


class ToolRegistry:
    """统一工具注册中心.

    管理多个 ToolProvider (内置、MCP、插件), 统一查询和激活。
    """

    def __init__(self, config: "Config | None" = None) -> None:
        self._config = config
        self._builtin = BuiltinToolProvider()
        # 工具名 → (Tool, provider_id) 映射
        self._tools: dict[str, tuple[Tool, str]] = {}
        # 工具名 → ToolDef 映射
        self._defs: dict[str, ToolDef] = {}

    def register(self, tool: Tool) -> None:
        """注册单个内置工具 (向后兼容旧 API)."""
        self._builtin.add_tool(tool)
        self._tools[tool.name] = (tool, "builtin")
        self._defs[tool.name] = tool.defn
        logger.debug("Registered tool: %s (group=%s)", tool.name, tool.defn.group.value)

    def register_provider(self, provider: ToolProvider) -> int:
        """注册一个工具提供者 (MCP、插件).

        Returns:
            注册的工具数量
        """
        count = 0
        for tool_def in provider.list_tool_defs():
            if tool_def.name in self._tools:
                logger.warning(
                    "工具名冲突: %s (已有: %s, 新: %s)",
                    tool_def.name,
                    self._tools[tool_def.name][1],
                    provider.provider_id,
                )
                continue
            tool = provider.get_tool(tool_def.name)
            if tool is not None:
                self._tools[tool_def.name] = (tool, provider.provider_id)
                self._defs[tool_def.name] = tool_def
                count += 1
        logger.info(
            "已注册提供者 %s: %d 工具", provider.provider_id, count
        )
        return count

    def unregister_provider(self, provider_id: str) -> int:
        """移除一个提供者的所有工具."""
        to_remove = [
            name for name, (_, pid) in self._tools.items() if pid == provider_id
        ]
        for name in to_remove:
            del self._tools[name]
            del self._defs[name]
        return len(to_remove)

    def list_providers(self) -> list[str]:
        """列出所有提供者 ID."""
        pids = {pid for _, (_, pid) in enumerate(self._tools.items()) if True}
        # 简化: 从 _tools 收集唯一 provider_id
        unique: set[str] = set()
        for _, pid in self._tools.values():
            unique.add(pid)
        return sorted(unique)

    def get(self, name: str) -> Tool | None:
        """获取工具实例."""
        entry = self._tools.get(name)
        return entry[0] if entry else None

    def get_def(self, name: str) -> ToolDef | None:
        """获取工具定义."""
        return self._defs.get(name)

    def get_provider_id(self, name: str) -> str | None:
        """获取工具所属的提供者 ID."""
        entry = self._tools.get(name)
        return entry[1] if entry else None

    @property
    def all_names(self) -> list[str]:
        return list(self._tools.keys())

    @property
    def all_defs(self) -> list[ToolDef]:
        return list(self._defs.values())

    def get_by_group(self, group: ToolGroup) -> list[ToolDef]:
        """获取某个分组的工具定义."""
        return [d for d in self._defs.values() if d.group == group]

    def get_active_tool_defs(self, active_groups: set[str]) -> list[ToolDef]:
        """获取当前激活的工具定义."""
        active_defs: list[ToolDef] = []
        for group_str in active_groups:
            try:
                group = ToolGroup(group_str)
            except ValueError:
                continue
            active_defs.extend(self.get_by_group(group))
        return active_defs

    def get_active_schemas(self, active_groups: set[str]) -> str:
        """生成激活工具的 schema 文本 (供 system prompt)."""
        lines: list[str] = []
        for group_str in ("read", "edit", "shell", "git", "meta"):
            if group_str not in active_groups:
                continue
            try:
                group = ToolGroup(group_str)
            except ValueError:
                continue
            tools_in_group = self.get_by_group(group)
            if tools_in_group:
                lines.append(f"[{group_str}]")
                for d in tools_in_group:
                    lines.append(f"  {d.name}: {d.description}")
        return "\n".join(lines)

    def should_activate_group(self, group: ToolGroup, current_step: int) -> bool:
        """判断某工具组是否应在当前步数激活."""
        tools_in_group = self.get_by_group(group)
        if not tools_in_group:
            return False
        min_tool_round = min(d.activation_round for d in tools_in_group)
        config_delay = self._config.tool_delay_rounds if self._config else 5
        threshold = max(min_tool_round, config_delay)
        return current_step >= threshold

    @property
    def builtin_provider(self) -> BuiltinToolProvider:
        return self._builtin
