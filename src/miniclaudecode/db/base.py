"""通用 CRUD 基类 — 所有数据库模块继承此类."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Any


class BaseRepository:
    """SQLite 数据库仓库基类.

    使用同步 sqlite3 + WAL 模式: 单 asyncio 线程中所有操作串行化,
    无需 aiosqlite 依赖。WAL 模式使读写可并发。
    """

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._local = threading.local()
        db_path.parent.mkdir(parents=True, exist_ok=True)

    @property
    def _conn(self) -> sqlite3.Connection:
        """获取当前线程的数据库连接 (懒初始化)."""
        if not hasattr(self._local, "conn") or self._local.conn is None:
            conn = sqlite3.connect(str(self._db_path))
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA busy_timeout=5000")
            conn.row_factory = sqlite3.Row
            self._local.conn = conn
        return self._local.conn

    def close(self) -> None:
        """关闭数据库连接."""
        if hasattr(self._local, "conn") and self._local.conn is not None:
            self._local.conn.close()
            self._local.conn = None

    def execute(self, sql: str, params: tuple | dict | None = None) -> sqlite3.Cursor:
        """执行 SQL 语句并返回 cursor."""
        if params is None:
            return self._conn.execute(sql)
        return self._conn.execute(sql, params)

    def execute_many(self, sql: str, param_list: list[tuple]) -> sqlite3.Cursor:
        """批量执行 SQL."""
        return self._conn.executemany(sql, param_list)

    def fetchone(self, sql: str, params: tuple | dict | None = None) -> sqlite3.Row | None:
        """执行查询并返回单行."""
        cur = self.execute(sql, params)
        return cur.fetchone()

    def fetchall(self, sql: str, params: tuple | dict | None = None) -> list[sqlite3.Row]:
        """执行查询并返回所有行."""
        cur = self.execute(sql, params)
        return cur.fetchall()

    def insert(self, sql: str, params: tuple | dict | None = None) -> int:
        """执行 INSERT 并返回 lastrowid."""
        cur = self.execute(sql, params)
        self._conn.commit()
        return cur.lastrowid

    def update(self, sql: str, params: tuple | dict | None = None) -> int:
        """执行 UPDATE/DELETE 并返回 rowcount."""
        cur = self.execute(sql, params)
        self._conn.commit()
        return cur.rowcount

    def commit(self) -> None:
        """手动提交事务."""
        self._conn.commit()

    @property
    def db_path(self) -> Path:
        return self._db_path
