"""BackgroundWorker — 异步任务池管理器."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from typing import TYPE_CHECKING, Any

from miniclaudecode.background.types import BackgroundTask, TaskProgress, TaskStatus

if TYPE_CHECKING:
    from miniclaudecode.runtime.event_bus import EventBus
    from miniclaudecode.tasks.database import TaskDatabase
    from miniclaudecode.background.registry import BackgroundTaskRegistry

logger = logging.getLogger(__name__)


class BackgroundWorker:
    """管理后台任务池.

    特性:
    - 可配置最大并发数 (默认 5)
    - 进度事件发射
    - 任务取消
    - 持久化到 TaskDatabase
    """

    def __init__(self, registry: "BackgroundTaskRegistry", *,
                 event_bus: "EventBus | None" = None,
                 task_db: "TaskDatabase | None" = None,
                 max_concurrent: int = 5) -> None:
        self._registry = registry
        self._event_bus = event_bus
        self._task_db = task_db
        self._max_concurrent = max_concurrent
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._running: dict[str, asyncio.Task] = {}
        self._tasks: dict[str, BackgroundTask] = {}

    async def submit(self, task: BackgroundTask) -> BackgroundTask:
        """提交后台任务.

        Args:
            task: 要执行的后台任务 (status 应为 PENDING)

        Returns:
            更新后的 BackgroundTask
        """
        handler = self._registry.get_handler(task.type)
        if handler is None:
            task.status = TaskStatus.FAILED
            task.error = f"Unknown task type: {task.type}"
            return task

        task.created_at = time.time()
        self._tasks[task.id] = task

        # 持久化
        if self._task_db:
            try:
                self._task_db.register_background_task(
                    task.id, getattr(task, "parent_task_id", ""), task.type,
                    bg_config=task.config,
                )
            except Exception:
                pass

        # 发射创建事件
        await self._emit("bg.task_created", task)

        # 启动异步执行
        async_task = asyncio.create_task(self._execute(task, handler))
        self._running[task.id] = async_task

        return task

    async def _execute(self, task: BackgroundTask, handler) -> None:
        """执行单个后台任务."""
        async with self._semaphore:
            task.status = TaskStatus.RUNNING
            task.started_at = time.time()
            await self._emit("bg.task_progress", task)

            async def emit_progress(progress: float, message: str) -> None:
                task.progress = progress
                await self._emit("bg.task_progress", task, message=message)

            try:
                task.result = await handler(task, emit_progress)
                task.status = TaskStatus.COMPLETED
                task.progress = 1.0
                task.completed_at = time.time()
                await self._emit("bg.task_completed", task)
            except asyncio.CancelledError:
                task.status = TaskStatus.CANCELLED
                task.completed_at = time.time()
                await self._emit("bg.task_cancelled", task)
            except Exception as exc:
                task.status = TaskStatus.FAILED
                task.error = str(exc)
                task.completed_at = time.time()
                await self._emit("bg.task_failed", task)
            finally:
                self._running.pop(task.id, None)
                # 更新持久化状态
                if self._task_db:
                    try:
                        self._task_db.update_background_task(
                            task.id, status=task.status.value,
                            progress=task.progress,
                            result={"result": str(task.result)} if task.result else None,
                            started=True, completed=True,
                        )
                    except Exception:
                        pass

    async def cancel(self, task_id: str) -> bool:
        """取消后台任务."""
        if task_id in self._running:
            self._running[task_id].cancel()
            return True
        return False

    def get_status(self, task_id: str) -> TaskStatus | None:
        """获取任务状态."""
        task = self._tasks.get(task_id)
        return task.status if task else None

    def get_result(self, task_id: str) -> Any:
        """获取任务结果 (阻塞等待完成)."""
        task = self._tasks.get(task_id)
        return task.result if task else None

    @property
    def active_count(self) -> int:
        return len(self._running)

    async def shutdown(self) -> None:
        """关闭 worker, 取消所有运行中的任务."""
        for task_id in list(self._running.keys()):
            self._running[task_id].cancel()
        # 等待取消完成
        if self._running:
            await asyncio.gather(*self._running.values(), return_exceptions=True)
        self._running.clear()
        self._tasks.clear()

    async def _emit(self, signal_name: str, task: BackgroundTask, message: str = "") -> None:
        """发射事件到 EventBus."""
        if not self._event_bus:
            return
        from miniclaudecode.runtime.signals import Event, Signal

        signal_map = {
            "bg.task_created": Signal.BG_TASK_CREATED,
            "bg.task_progress": Signal.BG_TASK_PROGRESS,
            "bg.task_completed": Signal.BG_TASK_COMPLETED,
            "bg.task_failed": Signal.BG_TASK_FAILED,
            "bg.task_cancelled": Signal.BG_TASK_CANCELLED,
        }
        signal = signal_map.get(signal_name)
        if signal is None:
            return

        await self._event_bus.publish(Event(
            signal=signal,
            source="background_worker",
            payload={
                "task_id": task.id,
                "task_type": task.type,
                "status": task.status.value,
                "progress": task.progress,
                "message": message,
            },
            session_id=task.session_id,
        ))
