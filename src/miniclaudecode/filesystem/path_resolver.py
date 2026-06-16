"""路径解析器 — 统一工作区 + 外部白名单文件访问控制."""

from __future__ import annotations

import fnmatch
import os
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path


class AccessType(str, Enum):
    READ = "read"
    WRITE = "write"
    EXECUTE = "execute"


@dataclass
class ResolvedPath:
    """路径解析结果.

    Attributes:
        original: 原始请求路径
        absolute: 规范化后的绝对路径
        is_workspace: 是否在工作区内
        is_whitelisted: 是否在显式白名单中
        access_granted: 是否授权访问
        deny_reason: 拒绝原因 (如有)
    """

    original: str
    absolute: Path
    is_workspace: bool = False
    is_whitelisted: bool = False
    access_granted: bool = False
    deny_reason: str = ""


class PathResolver:
    """路径解析器 — 规范化路径并检查访问权限.

    规则 (按优先级):
      1. 解析符号链接到目标 → 拒绝指向工作区/白名单外的链接
      2. 绝对路径在工作区内 → 允许 READ; WRITE 需额外检查
      3. 相对路径 → 相对于工作区根目录解析
      4. 白名单路径 → 允许所有访问类型
      5. 两项都不匹配 → 拒绝
      6. 拒绝模式 (glob) → 始终拒绝, 不论上述规则
    """

    DEFAULT_DENY_PATTERNS: list[str] = [
        ".git/*",
        ".git/**/*",
        "node_modules/*",
        "node_modules/**/*",
        "__pycache__/*",
        "__pycache__/**/*",
        "*.pyc",
    ]

    def __init__(
        self,
        workspace_root: Path,
        whitelist: set[Path] | None = None,
        deny_patterns: list[str] | None = None,
    ) -> None:
        self._workspace_root = workspace_root.resolve()
        self._whitelist: set[Path] = set()
        if whitelist:
            self._whitelist = {p.resolve() for p in whitelist}
        self._deny_patterns = deny_patterns or self.DEFAULT_DENY_PATTERNS

    @property
    def workspace_root(self) -> Path:
        return self._workspace_root

    @property
    def whitelist(self) -> frozenset[Path]:
        return frozenset(self._whitelist)

    def add_whitelist_entry(self, path: Path) -> None:
        """动态添加白名单路径."""
        resolved = path.resolve()
        if resolved.is_dir() or resolved.exists():
            self._whitelist.add(resolved)
        else:
            self._whitelist.add(resolved)

    def resolve(self, path: str, access: AccessType = AccessType.READ) -> ResolvedPath:
        """解析路径并检查访问权限.

        Args:
            path: 请求的路径 (绝对或相对)
            access: 请求的访问类型

        Returns:
            ResolvedPath 结果
        """
        original = path
        input_path = Path(path)

        # ── 解析为绝对路径 ──
        if input_path.is_absolute():
            # 尝试规范化 (包括符号链接解析)
            try:
                absolute = input_path.resolve()
            except OSError:
                # 路径不存在时 resolve() 可能失败, 用绝对路径
                absolute = input_path.absolute()
        else:
            absolute = (self._workspace_root / input_path).resolve()

        # ── 规则 1: 检查拒绝模式 ──
        for pattern in self._deny_patterns:
            rel = self._relative_to_any(absolute)
            if rel and self._match_deny_pattern(str(rel), pattern):
                return ResolvedPath(
                    original=original,
                    absolute=absolute,
                    deny_reason=f"匹配拒绝模式: {pattern}",
                )

        # ── 规则 2: 工作区内检查 ──
        try:
            if absolute.is_relative_to(self._workspace_root):
                # READ 在工作区内始终允许
                if access == AccessType.READ:
                    return ResolvedPath(
                        original=original,
                        absolute=absolute,
                        is_workspace=True,
                        access_granted=True,
                    )
                # WRITE/EXECUTE 还需要检查 deny 模式
                rel = str(absolute.relative_to(self._workspace_root))
                for pattern in self._deny_patterns:
                    if self._match_deny_pattern(rel, pattern):
                        return ResolvedPath(
                            original=original,
                            absolute=absolute,
                            is_workspace=True,
                            deny_reason=f"匹配拒绝模式: {pattern}",
                        )
                return ResolvedPath(
                    original=original,
                    absolute=absolute,
                    is_workspace=True,
                    access_granted=True,
                )
        except (ValueError, OSError):
            pass

        # ── 规则 3: 白名单检查 ──
        for whitelisted in self._whitelist:
            try:
                if absolute.is_relative_to(whitelisted) or absolute == whitelisted:
                    return ResolvedPath(
                        original=original,
                        absolute=absolute,
                        is_whitelisted=True,
                        access_granted=True,
                    )
            except (ValueError, OSError):
                pass

        # ── 规则 4: 都不匹配 → 拒绝 ──
        return ResolvedPath(
            original=original,
            absolute=absolute,
            deny_reason=f"路径不在工作区或白名单内: {absolute}",
        )

    def get_accessible_files(self, glob_pattern: str = "*") -> list[Path]:
        """返回工作区 + 白名单内匹配 glob 的文件列表."""
        import glob as glob_mod

        files: list[Path] = []

        # 工作区内的匹配文件
        pattern_path = str(self._workspace_root / glob_pattern)
        for f in glob_mod.glob(pattern_path, recursive=True):
            fp = Path(f).resolve()
            if fp.is_file():
                files.append(fp)

        # 白名单内的匹配文件
        for wl in self._whitelist:
            if wl.is_dir():
                for f in glob_mod.glob(str(wl / glob_pattern), recursive=True):
                    fp = Path(f).resolve()
                    if fp.is_file() and fp not in files:
                        files.append(fp)

        return sorted(files, key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True)

    def _relative_to_any(self, path: Path) -> Path | None:
        """返回路径相对于工作区根目录的相对路径 (如果可计算)."""
        try:
            return path.relative_to(self._workspace_root)
        except (ValueError, OSError):
            return None

    @staticmethod
    def _match_deny_pattern(relative_path: str, pattern: str) -> bool:
        """使用 fnmatch 进行跨平台 glob 匹配."""
        # 规范化路径分隔符
        normalized = relative_path.replace(os.sep, "/")
        normalized_pattern = pattern.replace(os.sep, "/")
        return fnmatch.fnmatch(normalized, normalized_pattern)
