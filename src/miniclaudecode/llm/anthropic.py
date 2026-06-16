"""Anthropic API 适配器."""

import json
from typing import Any, AsyncIterator

import anthropic

from ..core.state import ToolCall
from ..utils.logging import get_logger
from .base import LLMBackend, LLMResponse, ToolDef
from .retry import with_retry

logger = get_logger()


class AnthropicBackend(LLMBackend):
    """Anthropic Claude API 适配器."""

    def __init__(
        self,
        api_key: str,
        model: str = "claude-sonnet-4-6",
        base_url: str | None = None,
        max_tokens: int = 8192,
        temperature: float = 0.0,
    ) -> None:
        client_kwargs: dict[str, Any] = {"api_key": api_key}
        if base_url:
            client_kwargs["base_url"] = base_url
        self._client = anthropic.AsyncAnthropic(**client_kwargs)
        self._model = model
        self._max_tokens = max_tokens
        self._temperature = temperature  # noqa: RUF009

    async def chat(
        self,
        messages: list[dict[str, object]],
        tools: list[ToolDef],
        system_prompt: str,
    ) -> LLMResponse:
        """非流式调用 Anthropic API."""
        return await with_retry(lambda: self._chat_impl(messages, tools, system_prompt))

    async def _chat_impl(
        self,
        messages: list[dict[str, object]],
        tools: list[ToolDef],
        system_prompt: str,
    ) -> LLMResponse:
        anthropic_tools = _to_anthropic_tools(tools) if tools else None
        anthropic_messages = _to_anthropic_messages(messages)

        # System prompt as cache-managed blocks
        system_blocks = _build_system_blocks(system_prompt)

        kwargs: dict[str, Any] = {
            "model": self._model,
            "max_tokens": self._max_tokens,
            "system": system_blocks,
            "messages": anthropic_messages,
        }
        if anthropic_tools:
            kwargs["tools"] = anthropic_tools
        else:
            kwargs["temperature"] = self._temperature

        response = await self._client.messages.create(**kwargs)

        # Parse tool calls
        tool_calls: list[ToolCall] = []
        text_parts: list[str] = []
        for block in response.content:
            if block.type == "text":
                text_parts.append(block.text)
            elif block.type == "tool_use":
                tool_calls.append(ToolCall(
                    id=block.id,
                    name=block.name,
                    arguments=block.input if isinstance(block.input, dict) else {},
                ))

        from ..utils.telemetry import TokenUsage
        usage = TokenUsage(
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            cache_read_tokens=getattr(response.usage, "cache_read_input_tokens", 0),
            cache_write_tokens=getattr(response.usage, "cache_creation_input_tokens", 0),
        )

        return LLMResponse(
            text="\n".join(text_parts) if text_parts else None,
            tool_calls=tool_calls,
            token_usage=usage,
            stop_reason=response.stop_reason,
        )

    async def chat_stream(
        self,
        messages: list[dict[str, object]],
        tools: list[ToolDef],
        system_prompt: str,
    ) -> AsyncIterator[tuple[str, LLMResponse | None]]:
        """流式调用 Anthropic API."""
        anthropic_tools = _to_anthropic_tools(tools) if tools else None
        anthropic_messages = _to_anthropic_messages(messages)

        system_blocks = _build_system_blocks(system_prompt)

        kwargs: dict[str, Any] = {
            "model": self._model,
            "max_tokens": self._max_tokens,
            "system": system_blocks,
            "messages": anthropic_messages,
        }
        if anthropic_tools:
            kwargs["tools"] = anthropic_tools
        else:
            kwargs["temperature"] = self._temperature

        tool_blocks: dict[str, dict[str, Any]] = {}
        _index_to_block: dict[int, str] = {}  # content block index → block id
        text_parts: list[str] = []
        final_stop_reason: str | None = None
        final_usage = None

        async with self._client.messages.stream(**kwargs) as stream:
            async for event in stream:
                if event.type == "content_block_start":
                    if event.content_block.type == "tool_use":
                        bid = event.content_block.id
                        idx = getattr(event, "index", None)
                        tool_blocks[bid] = {
                            "id": bid,
                            "name": event.content_block.name,
                            "input_json": "",
                        }
                        if idx is not None:
                            _index_to_block[idx] = bid

                elif event.type == "content_block_delta":
                    if event.delta.type == "text_delta":
                        text_parts.append(event.delta.text)
                        yield (event.delta.text, None)
                    elif event.delta.type == "input_json_delta":
                        idx = getattr(event, "index", None)
                        if idx is not None and idx in _index_to_block:
                            bid = _index_to_block[idx]
                            if bid in tool_blocks:
                                tool_blocks[bid]["input_json"] += event.delta.partial_json

                elif event.type == "message_delta":
                    final_stop_reason = event.delta.stop_reason
                    if event.usage:
                        final_usage = event.usage

                elif event.type == "message_stop":
                    pass

        # Build final response
        tool_calls: list[ToolCall] = []
        for tb in tool_blocks.values():
            try:
                args = json.loads(tb["input_json"]) if tb["input_json"] else {}
            except json.JSONDecodeError:
                args = {}
            tool_calls.append(ToolCall(id=tb["id"], name=tb["name"], arguments=args))

        from ..utils.telemetry import TokenUsage
        usage = TokenUsage()
        if final_usage:
            usage = TokenUsage(
                input_tokens=final_usage.input_tokens,
                output_tokens=final_usage.output_tokens,
            )

        final_response = LLMResponse(
            text="".join(text_parts) if text_parts else None,
            tool_calls=tool_calls,
            token_usage=usage,
            stop_reason=final_stop_reason,
        )
        yield ("", final_response)


def _build_system_blocks(system_prompt: str) -> list[dict[str, Any]]:
    """构建 Anthropic system prompt 块列表，支持分段缓存标记.

    如果 system_prompt 是纯字符串，包装为单个块。
    如果是从 SystemPromptSegments.assemble() 来的拼接文本，
    尝试识别分段边界并标记前 3 段为 ephemeral cache.
    """
    # 检查是否为结构化分段 (来自 planner.build_system_prompt 的 SystemPromptSegments)
    if hasattr(system_prompt, "segments"):
        # SystemPromptSegments 对象 — 使用其分段信息
        segs = system_prompt  # type: ignore
        blocks: list[dict[str, Any]] = []
        cacheable_names = getattr(segs, "cacheable_names", ())
        for name, content in segs.segments:
            if not content:
                continue
            block: dict[str, Any] = {"type": "text", "text": content}
            if name in cacheable_names:
                block["cache_control"] = {"type": "ephemeral"}
            blocks.append(block)
        return blocks

    # 纯字符串 — 尝试按 "\n\n" 分段，前 3 段标记缓存
    parts = system_prompt.split("\n\n")
    # 合并太短的段到前一段
    merged: list[str] = []
    for p in parts:
        if merged and len(p) < 100:
            merged[-1] += "\n\n" + p
        else:
            merged.append(p)

    blocks: list[dict[str, Any]] = []
    for i, part in enumerate(merged):
        block: dict[str, Any] = {"type": "text", "text": part}
        if i < 3:  # 前 3 段标记 ephemeral
            block["cache_control"] = {"type": "ephemeral"}
        blocks.append(block)
    return blocks


def _to_anthropic_tools(tools: list[ToolDef]) -> list[dict[str, Any]]:
    """将 ToolDef 列表转换为 Anthropic tool 格式."""
    return [
        {
            "name": t.name,
            "description": t.description,
            "input_schema": {
                "type": "object",
                "properties": t.parameters.get("properties", {}),
                "required": t.parameters.get("required", []),
            },
        }
        for t in tools
    ]


def _to_anthropic_messages(messages: list[dict[str, object]]) -> list[dict[str, Any]]:
    """将内部消息格式转换为 Anthropic 消息格式.

    Anthropic API 要求: 一个 assistant 的所有 tool_use 的 tool_result
    必须合并在紧跟着的同一条 user message 中.
    """
    result: list[dict[str, Any]] = []
    pending_tool_results: list[dict[str, Any]] = []

    def _flush_tool_results() -> None:
        if pending_tool_results:
            result.append({"role": "user", "content": pending_tool_results.copy()})
            pending_tool_results.clear()

    for msg in messages:
        role = str(msg.get("role", "user"))
        raw_content = msg.get("content")
        content = str(raw_content) if raw_content else ""

        if role == "tool":
            pending_tool_results.append({
                "type": "tool_result",
                "tool_use_id": str(msg.get("tool_call_id", "")),
                "content": content,
            })
        elif role == "assistant" and "tool_calls" in msg:
            _flush_tool_results()
            tool_calls_data = msg["tool_calls"]
            content_blocks: list[dict[str, Any]] = []
            if msg.get("content"):
                content_blocks.append({"type": "text", "text": str(msg["content"])})
            tcs = tool_calls_data if isinstance(tool_calls_data, list) else []
            for tc in tcs:
                if isinstance(tc, dict):
                    fn = tc.get("function", {})
                    content_blocks.append({
                        "type": "tool_use",
                        "id": tc.get("id", ""),
                        "name": fn.get("name", "") if isinstance(fn, dict) else "",
                        "input": fn.get("arguments", {}) if isinstance(fn, dict) else {},
                    })
            result.append({"role": "assistant", "content": content_blocks})
        else:
            _flush_tool_results()
            result.append({"role": role, "content": content})

    _flush_tool_results()
    return result
