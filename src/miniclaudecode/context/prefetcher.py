"""异步预取 — 项目文件树、最近编辑、git status、BM25 索引."""

import asyncio
import os
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ..utils.logging import get_logger

if TYPE_CHECKING:
    from .retriever import BM25Retriever

logger = get_logger()


@dataclass
class ProjectTree:
    root: str
    files: list[str] = field(default_factory=list)
    last_updated: float = 0.0


class Prefetcher:
    """预取项目上下文 (文件树、最近编辑、git status、BM25 索引)."""

    def __init__(
        self,
        root_path: str = ".",
        retriever: "BM25Retriever | None" = None,
    ) -> None:
        self._root = os.path.abspath(root_path)
        self._tree: ProjectTree | None = None
        self._recent_edits: list[str] = []
        self._git_status_cache: str | None = None
        self._retriever = retriever

    async def prefetch_all(self) -> None:
        """启动所有预取任务."""
        await asyncio.gather(
            self.prefetch_file_tree(),
            self.prefetch_git_status(),
        )

    async def prefetch_file_tree(self, max_files: int = 500) -> ProjectTree:
        """预取项目文件树."""
        files: list[str] = []
        try:
            for dirpath, dirnames, filenames in os.walk(self._root):
                # Skip hidden dirs and common ignores
                dirnames[:] = [
                    d for d in dirnames
                    if not d.startswith(".") and d not in ("node_modules", "__pycache__", "venv", ".git")
                ]
                for f in filenames:
                    if not f.startswith("."):
                        files.append(os.path.relpath(
                            os.path.join(dirpath, f), self._root
                        ))
                if len(files) >= max_files:
                    break
        except OSError:
            pass

        import time
        self._tree = ProjectTree(
            root=self._root,
            files=files,
            last_updated=time.time(),
        )
        logger.debug(f"Prefetched file tree: {len(files)} files")
        return self._tree

    async def prefetch_git_status(self) -> str | None:
        """预取 git status."""
        import subprocess
        try:
            proc = await asyncio.create_subprocess_exec(
                "git", "status", "--short",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=self._root,
            )
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=5)
            self._git_status_cache = stdout.decode("utf-8", errors="replace") if stdout else ""
            return self._git_status_cache
        except Exception:
            return None

    def record_edit(self, file_path: str) -> None:
        """记录一次文件修改."""
        rel = os.path.relpath(file_path, self._root)
        if rel not in self._recent_edits:
            self._recent_edits.insert(0, rel)
            self._recent_edits = self._recent_edits[:50]
        # 更新 BM25 索引
        if self._retriever:
            try:
                abs_path = os.path.join(self._root, rel)
                if os.path.isfile(abs_path):
                    with open(abs_path, encoding="utf-8", errors="replace") as f:
                        content = f.read()
                    self._retriever.index_file(rel, content)
            except OSError:
                pass

    def search(self, query: str, top_k: int = 10) -> list[object]:
        """BM25 检索相关文件."""
        if not self._retriever:
            return []
        return self._retriever.search(query, top_k=top_k)

    @property
    def recent_edits(self) -> list[str]:
        return list(self._recent_edits)

    @property
    def file_tree(self) -> ProjectTree | None:
        return self._tree

    @property
    def retriever(self) -> object | None:
        return self._retriever
