"""停止条件判断."""

import signal
from typing import Callable

from ..config import Config
from ..utils.telemetry import SessionTelemetry
from .state import StopReason, TaskState


class Stopper:
    """判断 agent loop 是否应停止."""

    def __init__(self, config: Config, telemetry: SessionTelemetry) -> None:
        self._config = config
        self._telemetry = telemetry
        self._interrupted = False
        self._on_interrupt: Callable[[], None] | None = None

    def setup_signal_handlers(self) -> None:
        """注册 SIGINT 处理器."""

        def handler(signum: int, frame: object) -> None:
            self._interrupted = True

        try:
            signal.signal(signal.SIGINT, handler)
        except ValueError:
            # 非主线程无法设置 signal handler
            pass

    def should_stop(self, state: TaskState) -> tuple[bool, StopReason | None]:
        """检查是否应停止循环."""
        # 用户中断
        if self._interrupted:
            return True, StopReason.USER_INTERRUPT

        # 达到最大步数
        if state.current_step >= self._config.max_steps:
            return True, StopReason.MAX_STEPS

        # 超出 cost 预算
        if self._telemetry.total_cost_usd >= self._config.cost_limit_usd:
            return True, StopReason.COST_LIMIT

        # LLM 已声明任务完成 (由 planner 设置)
        if state.stop_reason is not None:
            return True, state.stop_reason

        return False, None

    @property
    def interrupted(self) -> bool:
        return self._interrupted
