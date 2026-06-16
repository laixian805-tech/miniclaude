"""FTS5 全文检索 — 基于 SQLite FTS5 的文件内容搜索, 替代 BM25."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from miniclaudecode.memory.database import MemoryDatabase


@dataclass
class SearchResult:
    """检索结果."""
    file_path: str
    score: float
    snippet: str = ""


class FTS5Retriever:
    """基于 SQLite FTS5 的文件内容检索器.

    替代旧的 BM25Retriever, 使用 file_index_fts 虚拟表进行全文搜索。
    """

    def __init__(self, db: "MemoryDatabase") -> None:
        self._db = db

    def index_file(self, file_path: str, content: str) -> None:
        """索引一个文件."""
        path = Path(file_path)
        mtime = path.stat().st_mtime if path.exists() else 0.0
        size = path.stat().st_size if path.exists() else 0
        self._db.index_file(
            file_path=file_path,
            content=content,
            content_hash="",
            mtime=mtime,
            size=size,
        )

    def remove_file(self, file_path: str) -> None:
        """从索引中移除文件."""
        self._db.unindex_file(file_path)

    def search(self, query: str, top_k: int = 10) -> list[SearchResult]:
        """FTS5 全文检索.

        Args:
            query: 搜索查询
            top_k: 返回结果数量

        Returns:
            SearchResult 列表, 按相关性排序
        """
        results = self._db.search_files(query, top_k=top_k)
        return [
            SearchResult(
                file_path=r["file_path"],
                score=r["score"],
                snippet=r.get("snippet", ""),
            )
            for r in results
        ]

    def reindex_all(self) -> int:
        """重建所有文件索引."""
        return self._db.reindex_all_files()
