"""工具执行器 — 事件驱动, 后台任务感知."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import TYPE_CHECKING

from miniclaudecode.core.state import ToolCall, ToolResult
from miniclaudecode.tools.base import SideEffect
from miniclaudecode.tools.registry import ToolRegistry

if TYPE_CHECKING:
    from miniclaudecode.runtime.event_bus import EventBus
    from miniclaudecode.background.worker import BackgroundWorker

logger = logging.getLogger(__name__)


class ExecutorError(Exception):
    """工具执行错误."""


class ToolExecutor:
    """按副作用分级执行工具调用.

    新增:
    - event_bus: 执行前后发射 STEP_TOOL_START / STEP_TOOL_DONE 事件
    - bg_worker: 长时间运行的 EXTERNAL 工具提交为后台任务
    """

    def __init__(self, registry: ToolRegistry, *,
                 event_bus: "EventBus | None" = None,
                 bg_worker: "BackgroundWorker | None" = None) -> None:
        self._registry = registry
        self._write_lock = asyncio.Lock()
        self._event_bus = event_bus
        self._bg_worker = bg_worker

    async def execute(self, calls: list[ToolCall]) -> list[ToolResult]:
        """执行一批工具调用, 结果顺序与输入一致."""
        if not calls:
            return []

        indexed_pure: list[tuple[int, ToolCall]] = []
        indexed_mutating: list[tuple[int, ToolCall]] = []
        indexed_external: list[tuple[int, ToolCall]] = []

        for idx, call in enumerate(calls):
            tool_def = self._registry.get_def(call.name)
            if tool_def is None:
                indexed_pure.append((idx, call))
                continue
            if tool_def.side_effect == SideEffect.PURE:
                indexed_pure.append((idx, call))
            elif tool_def.side_effect == SideEffect.MUTATING:
                indexed_mutating.append((idx, call))
            else:
                indexed_external.append((idx, call))

        results: dict[int, ToolResult] = {}

        # PURE: 并发执行
        if indexed_pure:
            pure_tasks = [self._run(call) for _, call in indexed_pure]
            pure_results = await asyncio.gather(*pure_tasks, return_exceptions=True)
            for (idx, _), result in zip(indexed_pure, pure_results):
                results[idx] = self._unwrap(
                    result,
                    indexed_pure[0][1] if indexed_pure else ToolCall(id="", name=""),
                )

        # MUTATING: 串行 + 文件锁
        for idx, call in indexed_mutating:
            async with self._write_lock:
                results[idx] = await self._run(call)

        # EXTERNAL: 串行
        for idx, call in indexed_external:
            results[idx] = await self._run(call)

        return [results[i] for i in range(len(calls)) if i in results]

    async def _run(self, call: ToolCall) -> ToolResult:
        """执行单个工具调用, 带事件发射."""
        tool = self._registry.get(call.name)

        # 发射开始事件
        if self._event_bus:
            from miniclaudecode.runtime.signals import Event, Signal
            await self._event_bus.publish(Event(
                signal=Signal.STEP_TOOL_START,
                source="tool_executor",
                payload={"tool_name": call.name, "call_id": call.id},
                session_id=getattr(call, "session_id", ""),
            ))

        if tool is None:
            result = ToolResult(
                tool_call_id=call.id, name=call.name,
                success=False, error=f"Unknown tool: {call.name}",
            )
        else:
            start = time.perf_counter()
            try:
                result = await asyncio.wait_for(tool.execute(call), timeout=120)
                result.latency_ms = (time.perf_counter() - start) * 1000
            except asyncio.TimeoutError:
                result = ToolResult(
                    tool_call_id=call.id, name=call.name,
                    success=False, error="Tool execution timed out (120s)",
                    latency_ms=(time.perf_counter() - start) * 1000,
                )
            except Exception as exc:
                logger.error("Tool %s failed: %s", call.name, exc)
                result = ToolResult(
                    tool_call_id=call.id, name=call.name,
                    success=False, error=str(exc),
                    latency_ms=(time.perf_counter() - start) * 1000,
                )

        # 发射完成事件
        if self._event_bus:
            await self._event_bus.publish(Event(
                signal=Signal.STEP_TOOL_DONE,
                source="tool_executor",
                payload={
                    "tool_name": call.name, "call_id": call.id,
                    "success": result.success,
                    "arguments": call.arguments,
                },
                session_id=getattr(call, "session_id", ""),
            ))

        return result

    def _unwrap(self, result: object, fallback_call: ToolCall) -> ToolResult:
        if isinstance(result, ToolResult):
            return result
        if isinstance(result, BaseException):
            return ToolResult(
                tool_call_id=fallback_call.id, name=fallback_call.name,
                success=False, error=str(result),
            )
        return ToolResult(
            tool_call_id=fallback_call.id, name=fallback_call.name,
            success=False, error="Unexpected result type",
        )
