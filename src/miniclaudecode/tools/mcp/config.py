"""MCP 配置 — 解析 mcp_config.json 文件."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class MCPServerConfig:
    """单个 MCP 服务器配置."""

    name: str
    command: str
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    transport: str = "stdio"  # stdio | sse

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "command": self.command,
            "args": self.args,
            "env": self.env,
            "transport": self.transport,
        }


class MCPConfig:
    """MCP 配置文件加载器.

    JSON 格式:
    {
        "servers": [
            {
                "name": "filesystem",
                "command": "npx",
                "args": ["-y", "@anthropic-ai/mcp-filesystem", "/path"],
                "env": {"NODE_ENV": "production"},
                "transport": "stdio"
            }
        ]
    }
    """

    def __init__(self, config_path: Path | str | None = None) -> None:
        self._servers: list[MCPServerConfig] = []
        if config_path:
            self.load(config_path)

    @property
    def servers(self) -> list[MCPServerConfig]:
        return list(self._servers)

    def load(self, config_path: Path | str) -> list[MCPServerConfig]:
        """加载并验证 MCP 配置文件."""
        path = Path(config_path)
        if not path.exists():
            logger.warning("MCP 配置文件不存在: %s", path)
            return []

        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            logger.error("读取 MCP 配置文件失败: %s", exc)
            return []

        if not isinstance(data, dict):
            logger.error("MCP 配置必须是 JSON 对象")
            return []

        servers_data = data.get("servers", [])
        if not isinstance(servers_data, list):
            logger.error("MCP 配置 'servers' 必须是数组")
            return []

        for sd in servers_data:
            try:
                server = MCPServerConfig(
                    name=sd["name"],
                    command=sd["command"],
                    args=sd.get("args", []),
                    env=sd.get("env", {}),
                    transport=sd.get("transport", "stdio"),
                )
                self._servers.append(server)
                logger.info("已加载 MCP 服务器配置: %s", server.name)
            except KeyError as exc:
                logger.error("MCP 服务器配置缺少必需字段: %s", exc)

        return self.servers

    def add_server(self, server: MCPServerConfig) -> None:
        self._servers.append(server)
