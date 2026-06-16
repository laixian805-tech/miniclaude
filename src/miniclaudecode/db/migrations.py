"""数据库迁移运行器 — 基于版本化 SQL 文件的增量迁移."""

from __future__ import annotations

import logging
from pathlib import Path

logger = logging.getLogger(__name__)


class MigrationRunner:
    """读取 migrations/ 目录下按版本号前缀排序的 SQL 文件并执行.

    迁移追踪表:
        CREATE TABLE IF NOT EXISTS _migrations (
            version TEXT PRIMARY KEY,
            applied_at TEXT NOT NULL
        );

    特性:
    - 幂等: 已应用的迁移跳过
    - 事务: 每个迁移文件在一个事务中执行
    """

    def __init__(self, db_path: Path) -> None:
        import sqlite3
        self._db_path = db_path
        self._conn = sqlite3.connect(str(db_path))
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._ensure_tracking_table()

    def _ensure_tracking_table(self) -> None:
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS _migrations ("
            "  version TEXT PRIMARY KEY,"
            "  applied_at TEXT NOT NULL"
            ")"
        )
        self._conn.commit()

    def _get_applied_versions(self) -> set[str]:
        rows = self._conn.execute("SELECT version FROM _migrations").fetchall()
        return {r[0] for r in rows}

    def apply_pending(self, migrations_dir: Path) -> list[str]:
        """按版本号顺序应用所有未应用的迁移.

        Args:
            migrations_dir: 包含 .sql 文件的目录 (如 memory/migrations/)

        Returns:
            本次新应用的版本号列表
        """
        if not migrations_dir.is_dir():
            logger.warning("迁移目录不存在: %s", migrations_dir)
            return []

        sql_files = sorted(
            [f for f in migrations_dir.iterdir() if f.suffix == ".sql"],
            key=lambda f: f.name,
        )

        applied = self._get_applied_versions()
        newly_applied: list[str] = []

        for sql_file in sql_files:
            version = sql_file.stem  # e.g. "001_initial_schema"
            if version in applied:
                logger.debug("迁移已应用，跳过: %s", version)
                continue

            sql = sql_file.read_text(encoding="utf-8")
            logger.info("应用迁移: %s (%s)", version, sql_file.name)

            try:
                self._conn.executescript(sql)
                self._conn.execute(
                    "INSERT INTO _migrations (version, applied_at) VALUES (?, datetime('now'))",
                    (version,),
                )
                self._conn.commit()
                newly_applied.append(version)
                logger.info("迁移完成: %s", version)
            except Exception:
                self._conn.rollback()
                logger.exception("迁移失败: %s", version)
                raise

        return newly_applied

    def close(self) -> None:
        self._conn.close()
