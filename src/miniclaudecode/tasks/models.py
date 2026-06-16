"""Task 数据模型 — 任务持久化相关."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class TaskStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class TaskRecord:
    """任务记录."""
    id: str
    session_id: str
    task_description: str
    status: TaskStatus = TaskStatus.PENDING
    priority: int = 0
    config_json: str = "{}"
    created_at: str = ""
    updated_at: str = ""
    completed_at: str | None = None


@dataclass
class TaskStepRecord:
    """任务步数记录."""
    id: int = 0
    task_id: str = ""
    step_index: int = 0
    state_json: str = "{}"
    created_at: str = ""


@dataclass
class TaskResultRecord:
    """任务结果记录."""
    id: int = 0
    task_id: str = ""
    result_json: str = "{}"
    created_at: str = ""


@dataclass
class CheckpointRecord:
    """任务检查点记录."""
    id: int = 0
    task_id: str = ""
    checkpoint_data_json: str = "{}"
    created_at: str = ""


@dataclass
class BackgroundTaskRecord:
    """后台任务记录."""
    id: str
    task_id: str
    bg_type: str
    bg_config_json: str = "{}"
    status: str = "pending"
    progress: float = 0.0
    result_json: str | None = None
    created_at: str = ""
    started_at: str | None = None
    completed_at: str | None = None
