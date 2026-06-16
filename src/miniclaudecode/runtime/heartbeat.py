"""HeartbeatService — 定期检查 cost 预算, 文件新鲜度, 后台任务状态."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import TYPE_CHECKING

from miniclaudecode.runtime.signals import Event, Signal

if TYPE_CHECKING:
    from miniclaudecode.runtime.event_bus import EventBus
    from miniclaudecode.config import Config
    from miniclaudecode.utils.telemetry import SessionTelemetry

logger = logging.getLogger(__name__)


class HeartbeatService:
    """心跳服务 — 后台周期性监控.

    检查:
    - Cost 预算超限 → 发射 STOP_COST_LIMIT
    - 文件新鲜度 (每 10s)
    - 后台任务心跳 (每 2s)
    """

    def __init__(self, event_bus: "EventBus", config: "Config",
                 telemetry: "SessionTelemetry | None" = None,
                 freshness_tracker: object = None,
                 bg_worker: object = None) -> None:
        self._event_bus = event_bus
        self._config = config
        self._telemetry = telemetry
        self._freshness = freshness_tracker
        self._bg_worker = bg_worker
        self._running = False
        self._task: asyncio.Task | None = None
        # 检查间隔
        self._cost_check_interval = 1.0
        self._freshness_check_interval = 10.0
        self._bg_check_interval = 2.0
        self._last_freshness_check = 0.0
        self._last_bg_check = 0.0

    async def start(self, session_id: str) -> None:
        """启动心跳循环."""
        self._running = True
        self._task = asyncio.create_task(self._loop(session_id))

    async def stop(self) -> None:
        """停止心跳循环."""
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def _loop(self, session_id: str) -> None:
        """心跳主循环."""
        while self._running:
            now = time.time()

            # 1. Cost 预算检查 (每次循环)
            await self._check_cost_limit(session_id)

            # 2. 文件新鲜度 (每 10s)
            if now - self._last_freshness_check >= self._freshness_check_interval:
                await self._check_freshness(session_id)
                self._last_freshness_check = now

            # 3. 后台任务 (每 2s)
            if now - self._last_bg_check >= self._bg_check_interval:
                # bg_worker 健康检查 (发射心跳事件)
                await self._event_bus.publish(Event(
                    signal=Signal.BG_TASK_PROGRESS,
                    source="heartbeat",
                    payload={"heartbeat": now, "active_tasks": getattr(self._bg_worker, "active_count", 0) if self._bg_worker else 0},
                    session_id=session_id,
                ))
                self._last_bg_check = now

            await asyncio.sleep(self._cost_check_interval)

    async def _check_cost_limit(self, session_id: str) -> None:
        """检查 cost 预算是否超限."""
        if not self._telemetry:
            return
        if self._telemetry.total_cost_usd >= self._config.cost_limit_usd:
            await self._event_bus.publish(Event(
                signal=Signal.STOP_COST_LIMIT,
                source="heartbeat",
                payload={
                    "current_cost": self._telemetry.total_cost_usd,
                    "limit": self._config.cost_limit_usd,
                },
                session_id=session_id,
            ))

    async def _check_freshness(self, session_id: str) -> None:
        """检查文件新鲜度."""
        if not self._freshness:
            return
        try:
            stale = self._freshness.check_staleness()
            for s in stale:
                await self._event_bus.publish(Event(
                    signal=Signal.FILE_STALE,
                    source="heartbeat",
                    payload={"file_path": getattr(s, "file_path", str(s)), "message": getattr(s, "message", str(s))},
                    session_id=session_id,
                ))
        except Exception:
            pass
