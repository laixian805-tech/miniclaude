"""TaskOrchestrator — 会话生命周期状态机.

管理: create → running → stopping → stopped 流程,
含 checkpoint 保存和 session resume.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from typing import TYPE_CHECKING, Any

from miniclaudecode.runtime.signals import Event, Signal

if TYPE_CHECKING:
    from miniclaudecode.runtime.event_bus import EventBus
    from miniclaudecode.tasks.manager import TaskManager
    from miniclaudecode.core.state import TaskState

logger = logging.getLogger(__name__)


class SessionContext:
    """会话上下文 — 聚合运行时所有子系统引用."""

    def __init__(self, session_id: str, task: str) -> None:
        self.session_id = session_id
        self.task = task
        # 以下由 AgentRuntime.initialize() 填充
        self.event_bus: "EventBus | None" = None
        self.config: Any = None
        self.path_resolver: Any = None
        self.access_policy: Any = None
        self.tool_registry: Any = None
        self.memory_store: Any = None
        self.memory_db: Any = None
        self.task_manager: "TaskManager | None" = None
        self.audit_logger: Any = None


class TaskOrchestrator:
    """任务编排器 — 管理会话生命周期.

    流程:
      session_started → loop (step_starting → step_observed → step_planned
      → step_executing → step_completed)* → session_ended
    """

    def __init__(self, event_bus: "EventBus", task_manager: "TaskManager | None" = None) -> None:
        self._event_bus = event_bus
        self._task_manager = task_manager
        self._active_sessions: dict[str, SessionContext] = {}
        self._cancel_flags: dict[str, asyncio.Event] = {}

    async def start_session(self, task: str, *,
                            session_id: str | None = None,
                            task_id: str | None = None) -> SessionContext:
        """开始一个新会话.

        Args:
            task: 任务描述
            session_id: 会话 ID (不提供则生成)
            task_id: 任务持久化 ID

        Returns:
            SessionContext 聚合
        """
        sid = session_id or uuid.uuid4().hex[:12]
        ctx = SessionContext(sid, task)

        # 创建 task 记录
        if self._task_manager:
            self._task_manager.create(
                task=task, session_id=sid,
                task_id=task_id or sid,
            )

        self._active_sessions[sid] = ctx
        self._cancel_flags[sid] = asyncio.Event()

        # 发射 SESSION_STARTED
        await self._event_bus.publish(Event(
            signal=Signal.SESSION_STARTED,
            source="orchestrator",
            payload={"task": task, "task_id": task_id},
            session_id=sid,
        ))

        return ctx

    async def resume_session(self, task_id: str) -> SessionContext | None:
        """从检查点恢复会话."""
        if not self._task_manager:
            logger.error("TaskManager 不可用, 无法恢复")
            return None

        resume_data = self._task_manager.resume(task_id)
        if not resume_data:
            logger.error("找不到任务: %s", task_id)
            return None

        task = resume_data["task_record"]["task_description"]
        sid = resume_data["task_record"]["session_id"]
        ctx = SessionContext(sid, task)

        self._active_sessions[sid] = ctx
        self._cancel_flags[sid] = asyncio.Event()

        # 发射 TASK_RESUMED
        await self._event_bus.publish(Event(
            signal=Signal.TASK_RESUMED,
            source="orchestrator",
            payload={
                "task_id": task_id,
                "checkpoint": resume_data.get("checkpoint"),
            },
            session_id=sid,
        ))

        return ctx

    async def end_session(self, session_id: str, stop_reason: str) -> None:
        """结束会话."""
        # SESSION_ENDING
        await self._event_bus.publish(Event(
            signal=Signal.SESSION_ENDING,
            source="orchestrator",
            payload={"stop_reason": stop_reason},
            session_id=session_id,
        ))

        # Save to task manager
        if self._task_manager:
            if stop_reason == "task_done":
                self._task_manager.complete(session_id)
            else:
                self._task_manager.fail(session_id)

        # SESSION_ENDED
        await self._event_bus.publish(Event(
            signal=Signal.SESSION_ENDED,
            source="orchestrator",
            payload={"stop_reason": stop_reason},
            session_id=session_id,
        ))

        self._active_sessions.pop(session_id, None)
        self._cancel_flags.pop(session_id, None)

    async def cancel_session(self, session_id: str) -> bool:
        """请求取消会话."""
        flag = self._cancel_flags.get(session_id)
        if flag:
            flag.set()
            if self._task_manager:
                self._task_manager.cancel(session_id)
            return True
        return False

    def is_cancelled(self, session_id: str) -> bool:
        """检查会话是否被取消."""
        flag = self._cancel_flags.get(session_id)
        return flag.is_set() if flag else False
