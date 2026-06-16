"""后台任务框架 — 异步任务池, 持久化, 进度跟踪."""

from miniclaudecode.background.registry import BackgroundTaskRegistry, create_default_registry
from miniclaudecode.background.types import BackgroundTask, TaskProgress, TaskStatus
from miniclaudecode.background.worker import BackgroundWorker

__all__ = [
    "BackgroundTask",
    "BackgroundTaskRegistry",
    "BackgroundWorker",
    "TaskProgress",
    "TaskStatus",
    "create_default_registry",
]
