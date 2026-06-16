"""新鲜度提醒 — 检测文件过期."""

import os
import time
from dataclasses import dataclass, field

from ..utils.logging import get_logger

logger = get_logger()


@dataclass
class FreshnessWarning:
    file_path: str
    read_at: float
    current_mtime: float
    message: str


class FreshnessTracker:
    """跟踪文件读取时间，检测外部修改."""

    STALE_THRESHOLD_SECONDS: float = 30.0  # 30 秒内 read 的视为新鲜

    def __init__(self) -> None:
        self._reads: dict[str, float] = {}  # file_path → read_timestamp

    def record_read(self, file_path: str) -> None:
        """记录文件读取."""
        abs_path = os.path.abspath(file_path)
        self._reads[abs_path] = time.time()

    def check_staleness(self) -> list[FreshnessWarning]:
        """检查所有已读文件是否被外部修改."""
        warnings: list[FreshnessWarning] = []
        for file_path, read_time in list(self._reads.items()):
            try:
                current_mtime = os.path.getmtime(file_path)
            except OSError:
                # File deleted
                del self._reads[file_path]
                continue

            if current_mtime > read_time:
                warnings.append(FreshnessWarning(
                    file_path=file_path,
                    read_at=read_time,
                    current_mtime=current_mtime,
                    message=f"File {file_path} was modified externally since last read.",
                ))

            # Clean up stale entries (> 1 hour)
            if time.time() - read_time > 3600:
                del self._reads[file_path]

        if warnings:
            logger.warning(f"Freshness: {len(warnings)} file(s) modified externally")
        return warnings

    def is_fresh(self, file_path: str) -> bool:
        """检查文件是否在阈值时间内被读过."""
        abs_path = os.path.abspath(file_path)
        read_time = self._reads.get(abs_path, 0)
        return (time.time() - read_time) < self.STALE_THRESHOLD_SECONDS
