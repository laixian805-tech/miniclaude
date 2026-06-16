"""ToolProvider 协议 — 统一的工具提供者接口.

所有工具来源 (内置、MCP、插件) 实现此协议, 通过 ToolRegistry 统一注册.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from miniclaudecode.tools.base import Tool, ToolDef


class ToolProvider(ABC):
    """工具提供者协议.

    特性:
    - provider_id: 唯一标识 (如 "builtin", "mcp:filesystem", "plugin:myplugin")
    - list_tool_defs: 返回提供的所有工具定义
    - get_tool: 按名称获取工具实例
    - health_check: 检查提供者状态
    - initialize/cleanup: 生命周期管理
    """

    @property
    @abstractmethod
    def provider_id(self) -> str:
        """全局唯一的提供者 ID."""
        ...

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """人类可读的提供者名称."""
        ...

    @abstractmethod
    def list_tool_defs(self) -> list[ToolDef]:
        """返回此提供者提供的所有工具定义."""
        ...

    @abstractmethod
    def get_tool(self, name: str) -> Tool | None:
        """按名称获取工具实例."""
        ...

    @abstractmethod
    async def health_check(self) -> bool:
        """检查提供者是否健康 (连接正常、服务可用)."""
        ...

    @abstractmethod
    async def initialize(self) -> None:
        """初始化提供者 (建立连接、加载资源)."""
        ...

    @abstractmethod
    async def cleanup(self) -> None:
        """清理资源 (关闭连接、释放资源)."""
        ...


class PluginManifest:
    """插件元数据清单.

    用于插件的自描述 — 在使用 entry_points 或目录扫描时发现。
    """

    def __init__(
        self,
        name: str,
        version: str,
        description: str = "",
        provider_id: str = "",
        author: str = "",
        requires: list[str] | None = None,
    ) -> None:
        self.name = name
        self.version = version
        self.description = description
        self.provider_id = provider_id or name
        self.author = author
        self.requires = requires or []
