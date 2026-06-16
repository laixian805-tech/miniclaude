"""MCP 客户端 — 基于官方 MCP Python SDK 的工具提供者."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from miniclaudecode.tools.base import ToolDef, ToolGroup
from miniclaudecode.tools.protocol import ToolProvider

logger = logging.getLogger(__name__)


# 延迟导入 MCP SDK — 避免未安装时的导入失败
_MCP_AVAILABLE = False
try:
    from mcp import ClientSession, StdioServerParameters  # type: ignore
    from mcp.client.stdio import stdio_client  # type: ignore

    _MCP_AVAILABLE = True
except ImportError:
    logger.debug("MCP SDK 未安装, MCP 集成不可用")


class MCPClient(ToolProvider):
    """MCP 工具提供者 — 连接一个 MCP 服务器并将其工具暴露为内部工具.

    每个 MCPClient 实例对应一个 MCP 服务器配置。
    """

    def __init__(self, name: str, command: str, args: list[str] | None = None,
                 env: dict[str, str] | None = None,
                 transport: str = "stdio") -> None:
        self._name = name
        self._command = command
        self._args = args or []
        self._env = env or {}
        self._transport = transport
        self._session: Any = None
        self._read = None
        self._write = None
        self._connected = False
        self._tool_defs: list[ToolDef] = []

    @property
    def provider_id(self) -> str:
        return f"mcp:{self._name}"

    @property
    def provider_name(self) -> str:
        return f"MCP: {self._name}"

    @property
    def connected(self) -> bool:
        return self._connected

    async def initialize(self) -> None:
        """启动 MCP 子进程并建立会话."""
        if not _MCP_AVAILABLE:
            logger.warning("MCP SDK 未安装, 跳过 MCP 初始化")
            return
        await self._connect()

    async def _connect(self) -> None:
        """实际连接逻辑."""
        try:
            import os as _os

            full_env = _os.environ.copy()
            full_env.update(self._env)

            server_params = StdioServerParameters(
                command=self._command,
                args=self._args,
                env=full_env,
            )

            # stdio_client 返回一个 async context manager
            self._stdio_ctx = stdio_client(server_params)
            self._read, self._write = await self._stdio_ctx.__aenter__()

            self._session = ClientSession(self._read, self._write)
            await self._session.initialize()
            self._connected = True

            # 获取工具列表
            tools_result = await self._session.list_tools()
            self._tool_defs = []
            for mcp_tool in tools_result.tools:
                tool_def = ToolDef(
                    name=f"mcp__{self._name}__{mcp_tool.name}",
                    description=f"[MCP:{self._name}] {mcp_tool.description or mcp_tool.name}",
                    parameters=mcp_tool.inputSchema.get("properties", {}),
                    required=mcp_tool.inputSchema.get("required", []),
                    group=ToolGroup.READ,
                    side_effect="pure",
                    activation_round=0,
                    needs_confirm=False,
                )
                self._tool_defs.append(tool_def)

            logger.info("MCP 已连接: %s (%d 工具)", self._name, len(self._tool_defs))

        except Exception:
            logger.exception("MCP 连接失败: %s", self._name)
            self._connected = False

    async def cleanup(self) -> None:
        """断开 MCP 连接."""
        if hasattr(self, "_stdio_ctx") and self._stdio_ctx:
            try:
                await self._stdio_ctx.__aexit__(None, None, None)
            except Exception:
                pass
        self._connected = False
        self._session = None
        self._tool_defs = []

    async def health_check(self) -> bool:
        """检查连接状态."""
        if not self._connected or not self._session:
            return False
        try:
            # 简单的 ping: 列出工具
            await asyncio.wait_for(self._session.list_tools(), timeout=5.0)
            return True
        except Exception:
            return False

    def list_tool_defs(self) -> list[ToolDef]:
        return list(self._tool_defs)

    def get_tool(self, name: str) -> Any | None:
        """返回一个可执行的 MCP 工具包装器."""
        if not self._connected:
            return None

        # 去掉前缀获取原始工具名
        prefix = f"mcp__{self._name}__"
        if not name.startswith(prefix):
            return None

        original_name = name[len(prefix):]
        session = self._session

        class _MCPToolWrapper:
            def __init__(self, tool_def: ToolDef) -> None:
                self.defn = tool_def

            @property
            def name(self) -> str:
                return self.defn.name

            @property
            def side_effect(self) -> Any:
                from miniclaudecode.tools.base import SideEffect
                return SideEffect.PURE

            async def execute(self, call: Any) -> Any:
                from miniclaudecode.core.state import ToolResult

                try:
                    result = await asyncio.wait_for(
                        session.call_tool(original_name, call.arguments),
                        timeout=120,
                    )
                    # 提取文本内容
                    content_parts: list[str] = []
                    for c in result.content:
                        if hasattr(c, "text"):
                            content_parts.append(c.text)
                    return ToolResult(
                        tool_call_id=call.id,
                        name=call.name,
                        success=True,
                        output="\n".join(content_parts),
                    )
                except Exception as exc:
                    return ToolResult(
                        tool_call_id=call.id,
                        name=call.name,
                        success=False,
                        error=str(exc),
                    )

        for td in self._tool_defs:
            if td.name == name:
                return _MCPToolWrapper(td)

        return None
