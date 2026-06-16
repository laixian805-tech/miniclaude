"""会话状态机 — TaskState, StepResult, ToolCall, ToolResult."""

import json
import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

from ..utils.telemetry import TokenUsage


class StopReason(str, Enum):
    """停止原因."""

    TASK_DONE = "task_done"        # LLM 声明任务完成
    MAX_STEPS = "max_steps"        # 达到最大步数
    COST_LIMIT = "cost_limit"      # 超出 cost 预算
    USER_INTERRUPT = "user_interrupt"  # 用户中断
    ERROR = "error"                # 致命错误


class ToolCall(BaseModel):
    """单个工具调用."""

    id: str
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class ToolResult(BaseModel):
    """工具执行结果."""

    tool_call_id: str
    name: str
    success: bool
    output: str | None = None
    error: str | None = None
    latency_ms: float = 0.0


class StepResult(BaseModel):
    """单步执行结果."""

    step_index: int
    thought: str | None = None          # LLM 思考/文本输出
    tool_calls: list[ToolCall] = Field(default_factory=list)
    tool_results: list[ToolResult] = Field(default_factory=list)
    token_usage: TokenUsage = Field(default_factory=TokenUsage)
    cost: float = 0.0
    latency_ms: float = 0.0


class TaskState(BaseModel):
    """会话全局状态."""

    session_id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    task: str
    steps: list[StepResult] = Field(default_factory=list)
    token_usage: TokenUsage = Field(default_factory=TokenUsage)
    tool_invocations: int = 0
    start_time: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    stop_reason: StopReason | None = None

    # ── 工具组激活状态 ──
    active_tool_groups: set[str] = Field(default_factory=lambda: {"read"})
    read_files: dict[str, str] = Field(default_factory=dict)
    """已读文件追踪: {file_path: content_hash}"""

    # ── 权限 ──
    confirmed_dangers: set[str] = Field(default_factory=set)
    """本次会话已确认过的危险命令 hash"""

    def add_step(self, step: StepResult) -> None:
        self.steps.append(step)
        self.token_usage.add(step.token_usage)
        self.tool_invocations += len(step.tool_calls)

    @property
    def current_step(self) -> int:
        return len(self.steps)

    @property
    def is_done(self) -> bool:
        return self.stop_reason is not None
