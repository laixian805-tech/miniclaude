"""数据库连接路径管理 — 解析 DB 路径的优先级链."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from miniclaudecode.config import Config


class ConnectionManager:
    """管理 memory DB 和 task DB 的路径解析.

    Memory DB 路径优先级:
      1. CLI --db-path 参数
      2. MCC_DB_PATH 环境变量
      3. 项目级 .mcc/db/memory.db (默认)

    Task DB 路径: 始终为项目级 .mcc/db/tasks.db
    """

    DEFAULT_PROJECT_DB_DIR = ".mcc/db"
    MEMORY_DB_FILENAME = "memory.db"
    TASKS_DB_FILENAME = "tasks.db"

    @staticmethod
    def get_memory_db_path(config: Config) -> Path:
        """解析 memory 数据库路径 (走完整优先级链)."""
        # 1. CLI --db-path 参数
        if hasattr(config, "db_path") and config.db_path is not None:
            cli_path = Path(config.db_path)
            if cli_path.is_dir():
                return cli_path / ConnectionManager.MEMORY_DB_FILENAME
            return cli_path

        # 2. MCC_DB_PATH 环境变量
        env_path = os.getenv("MCC_DB_PATH")
        if env_path:
            env_p = Path(env_path)
            if env_p.is_dir():
                return env_p / ConnectionManager.MEMORY_DB_FILENAME
            return env_p

        # 3. 项目级默认
        return ConnectionManager.get_project_db_dir(config) / ConnectionManager.MEMORY_DB_FILENAME

    @staticmethod
    def get_tasks_db_path(config: Config) -> Path:
        """解析 task 数据库路径 (始终项目级)."""
        return ConnectionManager.get_project_db_dir(config) / ConnectionManager.TASKS_DB_FILENAME

    @staticmethod
    def get_project_db_dir(config: Config) -> Path:
        """获取项目数据库目录."""
        project_root = Path(config.project_dir).resolve()
        return project_root / ConnectionManager.DEFAULT_PROJECT_DB_DIR

    @staticmethod
    def ensure_db_dir(db_path: Path) -> Path:
        """确保数据库目录存在."""
        db_path.parent.mkdir(parents=True, exist_ok=True)
        return db_path
