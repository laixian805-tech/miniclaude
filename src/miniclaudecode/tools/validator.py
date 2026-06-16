"""read-before-edit 校验器 — 集成 PathResolver 路径检查."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

from miniclaudecode.core.state import TaskState, ToolCall
from miniclaudecode.utils.hashing import content_hash
from miniclaudecode.utils.logging import get_logger

if TYPE_CHECKING:
    from miniclaudecode.filesystem.path_resolver import PathResolver

logger = get_logger()


class ValidationError(Exception):
    """校验失败."""


class EditValidator:
    """编辑前校验器 — 四重校验.

    0. PathResolver 路径检查 (新增)
    1. 文件在当前会话中被读过
    2. 文件 mtime 未变
    3. 文件内容 hash 一致
    """

    def __init__(self, path_resolver: "PathResolver | None" = None) -> None:
        self._file_snapshots: dict[str, _FileSnapshot] = {}
        self._path_resolver = path_resolver

    def record_read(self, file_path: str) -> None:
        """记录一次文件读取."""
        abs_path = os.path.abspath(file_path)
        try:
            stat = os.stat(abs_path)
            self._file_snapshots[abs_path] = _FileSnapshot(
                mtime=stat.st_mtime,
                size=stat.st_size,
                hash=self._compute_hash(abs_path),
            )
        except OSError:
            pass

    def record_read_content(self, file_path: str, content: str) -> None:
        """记录已知内容的文件读取."""
        abs_path = os.path.abspath(file_path)
        try:
            stat = os.stat(abs_path)
        except OSError:
            return
        self._file_snapshots[abs_path] = _FileSnapshot(
            mtime=stat.st_mtime,
            size=stat.st_size,
            hash=content_hash(content),
        )

    async def validate(self, call: ToolCall, state: TaskState) -> ToolCall:
        """校验一个工具调用."""
        if call.name not in ("write_file", "apply_patch"):
            return call

        file_path = call.arguments.get("file_path") or call.arguments.get("path", "")
        if not file_path:
            return call

        abs_path = os.path.abspath(str(file_path))

        # Check 0: PathResolver 路径检查 (新增)
        if self._path_resolver:
            from miniclaudecode.filesystem.path_resolver import AccessType
            resolved = self._path_resolver.resolve(abs_path, AccessType.WRITE)
            if not resolved.access_granted:
                logger.warning("Write rejected by PathResolver: %s", resolved.deny_reason)
                return self._mark_failed(
                    call, f"Path access denied: {resolved.deny_reason}"
                )

        # Check 1: 文件是否被读过
        if abs_path not in self._file_snapshots:
            logger.warning("Edit rejected: %s was never read in this session", abs_path)
            return self._mark_failed(call, f"File not read: {abs_path}. Read the file first.")

        snapshot = self._file_snapshots[abs_path]

        # Check 2: mtime
        try:
            current_stat = os.stat(abs_path)
        except OSError as exc:
            return self._mark_failed(call, f"Cannot stat file: {exc}")

        if current_stat.st_mtime != snapshot.mtime:
            logger.warning("File %s mtime changed since last read. Re-reading.", abs_path)
            try:
                with open(abs_path, encoding="utf-8") as f:
                    new_content = f.read()
            except OSError as exc:
                return self._mark_failed(call, f"Cannot re-read modified file: {exc}")

            self.record_read_content(abs_path, new_content)
            snapshot.mtime = current_stat.st_mtime
            snapshot.size = current_stat.st_size

        # Check 2.5: size
        if current_stat.st_size != snapshot.size:
            logger.warning("File %s size changed: %d -> %d", abs_path, snapshot.size, current_stat.st_size)
            snapshot.size = current_stat.st_size

        # Check 3: hash
        current_hash = self._compute_hash(abs_path)
        if current_hash != snapshot.hash:
            logger.error("Edit rejected: %s content changed externally. Expected %s, got %s",
                         abs_path, snapshot.hash, current_hash)
            snapshot.mtime = current_stat.st_mtime
            snapshot.hash = current_hash
            snapshot.size = current_stat.st_size
            return self._mark_failed(
                call,
                f"File {abs_path} was modified externally. "
                "Latest content has been re-read. Please retry your edit.",
            )

        return call

    @staticmethod
    def _compute_hash(file_path: str) -> str:
        try:
            with open(file_path, "rb") as f:
                return content_hash(f.read())
        except OSError:
            return ""

    @staticmethod
    def _mark_failed(call: ToolCall, error: str) -> ToolCall:
        call.arguments["__validation_error__"] = error
        return call


class _FileSnapshot:
    __slots__ = ("mtime", "size", "hash")

    def __init__(self, mtime: float, size: int, hash: str) -> None:
        self.mtime = mtime
        self.size = size
        self.hash = hash
