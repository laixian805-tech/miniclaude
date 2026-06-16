"""事件信号枚举 + Event 数据类.

30+ 信号覆盖: 会话生命周期、步数生命周期、工具事件、文件事件、
记忆事件、上下文事件、后台任务事件、任务持久化事件、停止事件。
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Signal(str, Enum):
    """事件信号枚举."""

    # ── Session lifecycle ──
    SESSION_STARTED = "session.started"
    SESSION_ENDING = "session.ending"
    SESSION_ENDED = "session.ended"

    # ── Step lifecycle ──
    STEP_STARTING = "step.starting"
    STEP_OBSERVED = "step.observed"
    STEP_PLANNED = "step.planned"
    STEP_EXECUTING = "step.executing"
    STEP_TOOL_START = "step.tool_start"
    STEP_TOOL_DONE = "step.tool_done"
    STEP_COMPLETED = "step.completed"

    # ── Tool events ──
    TOOL_PERMISSION_CHECK = "tool.permission_check"
    TOOL_PERMISSION_DENY = "tool.permission_deny"
    TOOL_CONFIRM_NEEDED = "tool.confirm_needed"
    TOOL_VALIDATION_DONE = "tool.validation_done"
    TOOL_ERROR = "tool.error"
    TOOL_FIX_DETECTED = "tool.fix_detected"

    # ── File events ──
    FILE_READ = "file.read"
    FILE_WRITTEN = "file.written"
    FILE_STALE = "file.stale"
    FILE_INDEX_UPDATED = "file.index_updated"

    # ── Memory events ──
    MEMORY_PUT = "memory.put"
    MEMORY_PRODUCED = "memory.produced"

    # ── Context events ──
    CONTEXT_COMPRESSING = "context.compressing"
    CONTEXT_COMPRESSED = "context.compressed"
    PREFETCH_START = "context.prefetch_start"
    PREFETCH_COMPLETE = "context.prefetch_complete"

    # ── Background task events ──
    BG_TASK_CREATED = "bg.task_created"
    BG_TASK_PROGRESS = "bg.task_progress"
    BG_TASK_COMPLETED = "bg.task_completed"
    BG_TASK_FAILED = "bg.task_failed"
    BG_TASK_CANCELLED = "bg.task_cancelled"

    # ── Task persistence events ──
    TASK_CHECKPOINT_CREATED = "task.checkpoint_created"
    TASK_RESUMED = "task.resumed"

    # ── Stop events ──
    STOP_REQUESTED = "stop.requested"
    STOP_MAX_STEPS = "stop.max_steps"
    STOP_COST_LIMIT = "stop.cost_limit"
    STOP_USER_INTERRUPT = "stop.user_interrupt"
    STOP_ERROR = "stop.error"
    STOP_TASK_DONE = "stop.task_done"


@dataclass
class Event:
    """事件 — EventBus 上的消息单元.

    Attributes:
        signal: 信号类型
        source: 发布源模块名
        payload: 事件携带的任意数据
        session_id: 所属会话 ID
        timestamp: 发布时间 (epoch seconds)
        correlation_id: 事件链追踪 ID
    """

    signal: Signal
    source: str
    payload: dict[str, Any]
    session_id: str
    timestamp: float = field(default_factory=time.time)
    correlation_id: str = ""
