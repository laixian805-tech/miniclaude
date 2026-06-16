"""插件发现 — entry_points 和目录扫描."""

from __future__ import annotations

import importlib
import importlib.metadata
import logging
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from miniclaudecode.tools.protocol import ToolProvider

logger = logging.getLogger(__name__)

ENTRY_POINT_GROUP = "mcc.tools"


def discover_entry_points(group: str = ENTRY_POINT_GROUP) -> list["ToolProvider"]:
    """通过 importlib.metadata 发现注册的 entry points.

    pyproject.toml 示例:
        [project.entry-points."mcc.tools"]
        myplugin = "my_package.plugin:create_provider"
    """
    providers: list["ToolProvider"] = []
    try:
        entry_points = importlib.metadata.entry_points(group=group)
    except TypeError:
        # Python < 3.12 需要显式传递 group
        try:
            entry_points = importlib.metadata.entry_points()[group]
        except (KeyError, AttributeError):
            return providers

    for ep in entry_points:
        try:
            factory = ep.load()
            if callable(factory):
                provider = factory()
                if hasattr(provider, "provider_id"):
                    providers.append(provider)
                    logger.info("通过 entry_point 发现插件: %s (%s)", ep.name, provider.provider_id)
        except Exception:
            logger.exception("加载 entry_point 插件失败: %s", ep.name)

    return providers


def scan_directory(path: Path) -> list["ToolProvider"]:
    """扫描目录中的 Python 包, 寻找暴露 ToolProvider 的模块.

    扫描策略:
    1. 遍历 path 下的直接子目录
    2. 对每个包含 __init__.py 的子目录尝试导入
    3. 查找模块中所有 ToolProvider 子类的实例
    """
    from miniclaudecode.tools.protocol import ToolProvider

    providers: list["ToolProvider"] = []
    if not path.is_dir():
        return providers

    for child in sorted(path.iterdir()):
        if not child.is_dir() or child.name.startswith("_") or child.name.startswith("."):
            continue

        init_file = child / "__init__.py"
        if not init_file.is_file():
            continue

        try:
            # 动态导入子目录作为 Python 模块
            module_name = f"_mcc_plugin_{child.name}"
            spec = importlib.util.spec_from_file_location(module_name, str(init_file))
            if spec is None or spec.loader is None:
                continue
            module = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = module
            spec.loader.exec_module(module)

            # 查找 ToolProvider 子类的实例
            for attr_name in dir(module):
                attr = getattr(module, attr_name, None)
                if (
                    isinstance(attr, type)
                    and issubclass(attr, ToolProvider)
                    and attr is not ToolProvider
                ):
                    try:
                        provider = attr()
                        providers.append(provider)
                        logger.info("通过目录扫描发现插件: %s (%s)", child.name, provider.provider_id)
                    except Exception:
                        logger.exception("实例化插件失败: %s.%s", child.name, attr_name)

        except Exception:
            logger.exception("扫描插件目录失败: %s", child)

    return providers
