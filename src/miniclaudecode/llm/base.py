"""LLM 抽象基类 + 通用数据类型."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, AsyncIterator

from ..core.state import ToolCall
from ..utils.telemetry import TokenUsage


@dataclass
class ToolDef:
    """工具定义 (与 API 无关的中间表示)."""

    name: str
    description: str
    parameters: dict[str, Any]  # JSON Schema
    side_effect: str = "pure"   # pure | mutating | external


@dataclass
class LLMResponse:
    """LLM 统一响应."""

    text: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)
    token_usage: TokenUsage = field(default_factory=TokenUsage)
    stop_reason: str | None = None   # end_turn | max_tokens | tool_use | stop_sequence


@dataclass
class SystemPrompt:
    """结构化 System Prompt."""

    segments: list[tuple[str, bool]] = field(default_factory=list)
    # [(content, cacheable), ...]

    def add(self, content: str, cacheable: bool = False) -> None:
        self.segments.append((content, cacheable))

    def assemble(self) -> str:
        return "\n\n".join(content for content, _ in self.segments)


class LLMBackend(ABC):
    """LLM 后端抽象基类."""

    @abstractmethod
    async def chat(
        self,
        messages: list[dict[str, object]],
        tools: list[ToolDef],
        system_prompt: str,
    ) -> LLMResponse:
        """非流式聊天.

        tools 参数接受 list[ToolDef]，但子类实现也兼容 list[dict] 格式
        (由 registry.get_active_tool_defs 返回).
        """
        """非流式聊天."""
        ...

    @abstractmethod
    async def chat_stream(
        self,
        messages: list[dict[str, object]],
        tools: list[ToolDef],
        system_prompt: str,
    ) -> AsyncIterator[tuple[str, LLMResponse | None]]:
        """流式聊天 — yield (delta_text, final_response_on_last).

        最后一个 yield 携带完整的 LLMResponse (含 token_usage, tool_calls).
        """
        ...
