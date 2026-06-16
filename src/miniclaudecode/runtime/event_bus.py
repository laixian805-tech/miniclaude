"""异步发布/订阅事件总线.

特性:
- 信号类型路由: 订阅者按 Signal 枚举注册
- 优先级排序: 高优先级的处理器先执行
- 异常隔离: 一个处理器的异常不影响其他处理器
- 死信计数: 追踪失败的处理器数量
"""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from typing import Any, Awaitable, Callable, NamedTuple

from miniclaudecode.runtime.signals import Event, Signal

logger = logging.getLogger(__name__)

Handler = Callable[[Event], Awaitable[Any]]


class Subscription(NamedTuple):
    priority: int
    handler: Handler
    handle_id: int


class EventBus:
    """异步事件总线.

    使用方式:
        bus = EventBus()
        handle = await bus.subscribe(Signal.STEP_COMPLETED, my_handler, priority=10)
        await bus.publish(Event(...))
        await bus.unsubscribe(handle)
    """

    def __init__(self) -> None:
        self._subscriptions: dict[Signal, list[Subscription]] = defaultdict(list)
        self._next_id = 0
        self._dead_letter_count = 0

    async def subscribe(
        self,
        signal: Signal,
        handler: Handler,
        *,
        priority: int = 0,
    ) -> int:
        """订阅信号, 返回 handle_id (用于取消订阅)."""
        self._next_id += 1
        sub = Subscription(priority=priority, handler=handler, handle_id=self._next_id)
        self._subscriptions[signal].append(sub)
        # 按优先级降序排列
        self._subscriptions[signal].sort(key=lambda s: -s.priority)
        return sub.handle_id

    async def unsubscribe(self, handle_id: int) -> bool:
        """取消订阅, 返回是否成功."""
        for signal, subs in self._subscriptions.items():
            for i, sub in enumerate(subs):
                if sub.handle_id == handle_id:
                    del self._subscriptions[signal][i]
                    if not self._subscriptions[signal]:
                        del self._subscriptions[signal]
                    return True
        return False

    async def publish(self, event: Event) -> None:
        """发布事件 (fire-and-forget): 并发通知所有订阅者."""
        subs = self._subscriptions.get(event.signal, [])
        if not subs:
            return

        logger.debug("EventBus.publish: %s (%d handlers)", event.signal.value, len(subs))

        async def _safe_invoke(sub: Subscription) -> None:
            try:
                await sub.handler(event)
            except Exception:
                self._dead_letter_count += 1
                logger.exception(
                    "EventBus: handler 异常 [signal=%s, handler_id=%d]",
                    event.signal.value,
                    sub.handle_id,
                )

        await asyncio.gather(*(_safe_invoke(s) for s in subs))

    async def publish_and_collect(
        self,
        event: Event,
        timeout: float = 30.0,
    ) -> list[Any]:
        """发布事件并收集所有处理器的返回值.

        Args:
            event: 要发布的事件
            timeout: 单个处理器的超时秒数

        Returns:
            所有处理器的返回值列表 (排除 None 值)
        """
        subs = self._subscriptions.get(event.signal, [])
        if not subs:
            return []

        logger.debug(
            "EventBus.publish_and_collect: %s (%d handlers)",
            event.signal.value,
            len(subs),
        )

        async def _safe_collect(sub: Subscription) -> Any:
            try:
                return await asyncio.wait_for(sub.handler(event), timeout=timeout)
            except asyncio.TimeoutError:
                logger.error(
                    "EventBus: handler 超时 [signal=%s, handler_id=%d]",
                    event.signal.value,
                    sub.handle_id,
                )
                return None
            except Exception:
                self._dead_letter_count += 1
                logger.exception(
                    "EventBus: handler 异常 [signal=%s, handler_id=%d]",
                    event.signal.value,
                    sub.handle_id,
                )
                return None

        results = await asyncio.gather(*(_safe_collect(s) for s in subs))
        return [r for r in results if r is not None]

    @property
    def dead_letter_count(self) -> int:
        """返回累计处理器失败次数."""
        return self._dead_letter_count

    @property
    def subscription_count(self) -> dict[Signal, int]:
        """返回每个信号的订阅者数量."""
        return {sig: len(subs) for sig, subs in self._subscriptions.items()}
