"""OpenAI API 适配器."""

import json
from typing import Any

import openai

from ..core.state import ToolCall
from ..utils.logging import get_logger
from ..utils.telemetry import TokenUsage
from .base import LLMBackend, LLMResponse, ToolDef
from .retry import with_retry

logger = get_logger()


class OpenAIBackend(LLMBackend):
    """OpenAI / 兼容 API 适配器 (GPT-4, etc.)."""

    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4o",
        base_url: str | None = None,
        max_tokens: int = 8192,
        temperature: float = 0.0,
    ) -> None:
        client_kwargs: dict[str, Any] = {"api_key": api_key}
        if base_url:
            client_kwargs["base_url"] = base_url
        self._client = openai.AsyncOpenAI(**client_kwargs)
        self._model = model
        self._max_tokens = max_tokens
        self._temperature = temperature  # noqa: RUF009

    async def chat(
        self,
        messages: list[dict[str, object]],
        tools: list[ToolDef],
        system_prompt: str,
    ) -> LLMResponse:
        """非流式调用 OpenAI API."""
        return await with_retry(lambda: self._chat_impl(messages, tools, system_prompt))

    async def _chat_impl(
        self,
        messages: list[dict[str, object]],
        tools: list[ToolDef],
        system_prompt: str,
    ) -> LLMResponse:
        openai_tools = _to_openai_tools(tools) if tools else None
        # 处理结构化分段: 提取纯文本
        if hasattr(system_prompt, "assemble"):
            system_text = system_prompt.assemble()  # type: ignore
        else:
            system_text = str(system_prompt)
        openai_messages = _to_openai_messages(messages, system_text)

        kwargs: dict[str, Any] = {
            "model": self._model,
            "messages": openai_messages,
            "max_tokens": self._max_tokens,
        }
        if openai_tools:
            kwargs["tools"] = openai_tools
            kwargs["tool_choice"] = "auto"
        else:
            kwargs["temperature"] = self._temperature

        response = await self._client.chat.completions.create(**kwargs)
        choice = response.choices[0]
        msg = choice.message

        tool_calls: list[ToolCall] = []
        text = msg.content

        if msg.tool_calls:
            for tc in msg.tool_calls:
                try:
                    args = json.loads(tc.function.arguments)
                except json.JSONDecodeError:
                    args = {}
                tool_calls.append(ToolCall(
                    id=tc.id,
                    name=tc.function.name,
                    arguments=args,
                ))

        usage = TokenUsage()
        if response.usage:
            usage = TokenUsage(
                input_tokens=response.usage.prompt_tokens,
                output_tokens=response.usage.completion_tokens,
            )

        return LLMResponse(
            text=text,
            tool_calls=tool_calls,
            token_usage=usage,
            stop_reason=choice.finish_reason,
        )

    async def chat_stream(
        self,
        messages: list[dict[str, object]],
        tools: list[ToolDef],
        system_prompt: str,
    ) -> Any:
        """流式调用 OpenAI API."""
        openai_tools = _to_openai_tools(tools) if tools else None

        # Extract plain text from SystemPromptSegments if needed
        if hasattr(system_prompt, "assemble"):
            system_text = system_prompt.assemble()  # type: ignore
        else:
            system_text = str(system_prompt)
        openai_messages = _to_openai_messages(messages, system_text)

        kwargs: dict[str, Any] = {
            "model": self._model,
            "messages": openai_messages,
            "max_tokens": self._max_tokens,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if openai_tools:
            kwargs["tools"] = openai_tools
            kwargs["tool_choice"] = "auto"
        else:
            kwargs["temperature"] = self._temperature

        stream = await self._client.chat.completions.create(**kwargs)

        text_parts: list[str] = []
        tool_call_buffers: dict[int, dict[str, Any]] = {}
        final_usage = None
        final_finish_reason: str | None = None

        async for chunk in stream:
            if chunk.choices:
                delta = chunk.choices[0].delta
                if delta.content:
                    text_parts.append(delta.content)
                    yield (delta.content, None)

                if delta.tool_calls:
                    for tc in delta.tool_calls:
                        idx = tc.index
                        if idx not in tool_call_buffers:
                            tool_call_buffers[idx] = {
                                "id": tc.id or "",
                                "name": tc.function.name if tc.function else "",
                                "arguments": "",
                            }
                        buf = tool_call_buffers[idx]
                        if tc.id:
                            buf["id"] = tc.id
                        if tc.function:
                            if tc.function.name:
                                buf["name"] = tc.function.name
                            if tc.function.arguments:
                                buf["arguments"] += tc.function.arguments

                if chunk.choices[0].finish_reason:
                    final_finish_reason = chunk.choices[0].finish_reason

            if chunk.usage:
                final_usage = chunk.usage

        # Build final response
        tool_calls: list[ToolCall] = []
        for buf in sorted(tool_call_buffers.values(), key=lambda b: int(b.get("id", "0") or "0")):
            try:
                args = json.loads(buf["arguments"]) if buf["arguments"] else {}
            except json.JSONDecodeError:
                args = {}
            tool_calls.append(ToolCall(
                id=buf["id"],
                name=buf["name"],
                arguments=args,
            ))

        usage = TokenUsage()
        if final_usage:
            usage = TokenUsage(
                input_tokens=final_usage.prompt_tokens,
                output_tokens=final_usage.completion_tokens,
            )

        final_response = LLMResponse(
            text="".join(text_parts) if text_parts else None,
            tool_calls=tool_calls,
            token_usage=usage,
            stop_reason=final_finish_reason,
        )
        yield ("", final_response)


def _to_openai_tools(tools: list[ToolDef]) -> list[dict[str, Any]]:
    """将 ToolDef 列表转换为 OpenAI tool 格式."""
    return [
        {
            "type": "function",
            "function": {
                "name": t.name,
                "description": t.description,
                "parameters": {
                    "type": "object",
                    "properties": t.parameters.get("properties", {}),
                    "required": t.parameters.get("required", []),
                },
            },
        }
        for t in tools
    ]


def _to_openai_messages(
    messages: list[dict[str, object]],
    system_prompt: str,
) -> list[dict[str, Any]]:
    """将内部消息格式转换为 OpenAI 消息格式."""
    result: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]

    for msg in messages:
        role = str(msg.get("role", "user"))

        if role == "tool":
            result.append({
                "role": "tool",
                "tool_call_id": str(msg.get("tool_call_id", "")),
                "content": str(msg.get("content", "")),
            })
        elif role == "assistant" and "tool_calls" in msg:
            tcs = msg["tool_calls"]
            openai_tcs = []
            if isinstance(tcs, list):
                for tc in tcs:
                    if isinstance(tc, dict):
                        fn = tc.get("function", {})
                        openai_tcs.append({
                            "id": tc.get("id", ""),
                            "type": "function",
                            "function": {
                                "name": fn.get("name", "") if isinstance(fn, dict) else "",
                                "arguments": (
                                    json.dumps(fn.get("arguments", {}))
                                    if isinstance(fn, dict) else "{}"
                                ),
                            },
                        })
            entry: dict[str, Any] = {"role": "assistant"}
            if msg.get("content"):
                entry["content"] = str(msg["content"])
            if openai_tcs:
                entry["tool_calls"] = openai_tcs
            result.append(entry)
        else:
            result.append({"role": role, "content": str(msg.get("content", ""))})

    return result
