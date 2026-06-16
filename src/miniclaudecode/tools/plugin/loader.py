"""PluginLoader — 协调插件发现、加载、卸载."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING

from miniclaudecode.tools.plugin.discovery import discover_entry_points, scan_directory

if TYPE_CHECKING:
    from miniclaudecode.tools.protocol import ToolProvider

logger = logging.getLogger(__name__)


class PluginLoader:
    """插件加载器 — 发现并管理所有 ToolProvider.

    优先顺序: 目录扫描 > entry points (目录版本覆盖同名 entry point 版本).
    """

    def __init__(self, plugin_dirs: list[Path] | None = None) -> None:
        self._plugin_dirs = plugin_dirs or []
        self._providers: dict[str, "ToolProvider"] = {}

    def discover_all(self) -> list["ToolProvider"]:
        """运行双重发现, 返回去重后的提供者列表 (目录优先)."""
        providers: dict[str, "ToolProvider"] = {}

        # 1. Entry points 先注册
        for ep_provider in discover_entry_points():
            providers[ep_provider.provider_id] = ep_provider

        # 2. 目录扫描 (覆盖相同 provider_id 的 entry point 版本)
        for plugin_dir in self._plugin_dirs:
            for dir_provider in scan_directory(plugin_dir):
                if dir_provider.provider_id in providers:
                    logger.info(
                        "目录扫描插件覆盖 entry_point: %s", dir_provider.provider_id
                    )
                providers[dir_provider.provider_id] = dir_provider

        self._providers = providers
        return list(providers.values())

    async def load_all(self) -> list["ToolProvider"]:
        """发现并初始化所有提供者."""
        providers = self.discover_all()
        loaded: list["ToolProvider"] = []
        for p in providers:
            try:
                await p.initialize()
                if await p.health_check():
                    loaded.append(p)
                else:
                    logger.warning("插件健康检查失败: %s", p.provider_id)
            except Exception:
                logger.exception("加载插件失败: %s", p.provider_id)
        return loaded

    async def unload_all(self) -> None:
        """清理所有已加载的提供者."""
        for p in self._providers.values():
            try:
                await p.cleanup()
            except Exception:
                logger.exception("卸载插件时出错: %s", p.provider_id)
        self._providers.clear()

    @property
    def providers(self) -> dict[str, "ToolProvider"]:
        return dict(self._providers)
