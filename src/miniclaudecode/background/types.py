"""后台任务类型定义."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class TaskStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class TaskProgress:
    """任务进度更新."""
    progress: float = 0.0   # 0.0 - 1.0
    message: str = ""


@dataclass
class BackgroundTask:
    """后台任务."""

    id: str
    type: str                     # shell | web_search | file_scan | git_operation
    config: dict[str, Any] = field(default_factory=dict)
    status: TaskStatus = TaskStatus.PENDING
    progress: float = 0.0
    result: Any = None
    error: str | None = None
    created_at: float = 0.0
    started_at: float | None = None
    completed_at: float | None = None
    session_id: str = ""
