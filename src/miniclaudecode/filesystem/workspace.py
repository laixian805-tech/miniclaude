"""工作区值对象 — 项目根目录及衍生信息."""

from __future__ import annotations

import subprocess
from pathlib import Path


class Workspace:
    """项目工作区.

    Attributes:
        root: 项目根目录 (绝对路径)
        name: 项目名称 (派生自 root 目录名)
        git_root: Git 仓库根目录 (如有)
        file_tree: 缓存的文件树 (由 Prefetcher 填充)
    """

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.name = self.root.name or str(self.root)
        self.git_root: Path | None = self._detect_git_root()
        self.file_tree: list[str] = []

    def _detect_git_root(self) -> Path | None:
        """检测 Git 仓库根目录."""
        try:
            result = subprocess.run(
                ["git", "rev-parse", "--show-toplevel"],
                capture_output=True,
                text=True,
                cwd=str(self.root),
                timeout=5,
            )
            if result.returncode == 0:
                return Path(result.stdout.strip()).resolve()
        except (subprocess.TimeoutError, FileNotFoundError, OSError):
            pass
        return None

    def is_within_workspace(self, path: Path) -> bool:
        """检查路径是否在工作区内."""
        try:
            resolved = path.resolve()
            return resolved.is_relative_to(self.root)
        except (ValueError, OSError):
            return False

    def relative_path(self, absolute: Path) -> str | None:
        """返回相对于工作区根目录的路径."""
        try:
            return str(absolute.resolve().relative_to(self.root))
        except (ValueError, OSError):
            return None
