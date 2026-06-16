"""Agent 主循环 — 事件驱动版本 (observe → plan → act → update).

每个阶段通过 EventBus 发射事件, 通知所有订阅者 (memory producers, audit, etc.)
"""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Any

from miniclaudecode.core.state import StepResult, StopReason, TaskState
from miniclaudecode.core.planner import build_system_prompt
from miniclaudecode.core.stopper import Stopper
from miniclaudecode.runtime.signals import Event, Signal
from miniclaudecode.context.window import ConversationWindow, ConversationTurn
from miniclaudecode.context.compressor import ContextCompressor, CompressLevel
from miniclaudecode.utils.telemetry import SessionTelemetry, StepMetrics
from miniclaudecode.tools.registry import ToolRegistry
from miniclaudecode.tools.executor import ToolExecutor
from miniclaudecode.tools.validator import EditValidator
from miniclaudecode.tools.base import ToolGroup

if TYPE_CHECKING:
    from miniclaudecode.config import Config
    from miniclaudecode.llm.base import LLMBackend, LLMResponse
    from miniclaudecode.runtime.event_bus import EventBus
    from miniclaudecode.runtime.orchestrator import SessionContext
    from miniclaudecode.filesystem.workspace import Workspace
    from miniclaudecode.filesystem.path_resolver import PathResolver
    from miniclaudecode.memory.store import MemoryStore
    from miniclaudecode.tasks.manager import TaskManager

logger = logging.getLogger(__name__)


class AgentLoop:
    """事件驱动 Agent 主循环 (~180 lines)."""

    def __init__(
        self,
        config: "Config",
        llm: "LLMBackend",
        event_bus: "EventBus",
        *,
        registry: "ToolRegistry | None" = None,
        executor: "ToolExecutor | None" = None,
        validator: "EditValidator | None" = None,
        policy: Any = None,
        workspace: "Workspace | None" = None,
        path_resolver: "PathResolver | None" = None,
        memory_store: "MemoryStore | None" = None,
        task_manager: "TaskManager | None" = None,
        orchestrator: Any = None,
        bg_worker: Any = None,
        audit_logger: Any = None,
    ) -> None:
        self._config = config
        self._llm = llm
        self._event_bus = event_bus
        self._workspace = workspace
        self._path_resolver = path_resolver
        self._memory_store = memory_store
        self._task_manager = task_manager
        self._orchestrator = orchestrator
        self._bg_worker = bg_worker
        self._audit_logger = audit_logger

        # 使用注入的子系统, 或创建默认的
        self._registry = registry if registry is not None else ToolRegistry(config)
        self._validator = validator if validator is not None else EditValidator(path_resolver=path_resolver)
        self._executor = executor if executor is not None else ToolExecutor(self._registry, event_bus=event_bus, bg_worker=bg_worker)
        self._policy = policy
        self._compressor = ContextCompressor(budget_tokens=config.context_budget_tokens)

    async def run(self, ctx: "SessionContext") -> "TaskState":
        """执行任务直到完成."""
        state = TaskState(task=ctx.task, session_id=ctx.session_id)
        telemetry = SessionTelemetry(session_id=ctx.session_id)
        stopper = Stopper(self._config, telemetry)
        stopper.setup_signal_handlers()

        messages: list[dict] = [{"role": "user", "content": ctx.task}]
        cw = ConversationWindow(max_tokens=self._config.context_budget_tokens)
        cw.add_turn(ConversationTurn(
            role="user", content=ctx.task,
            token_count=cw.estimate_tokens(ctx.task),
        ))

        await self._event_bus.publish(Event(
            signal=Signal.SESSION_STARTED,
            source="agent_loop",
            payload={"task": ctx.task},
            session_id=ctx.session_id,
        ))

        while True:
            # ── Stop check ──
            if self._orchestrator and self._orchestrator.is_cancelled(ctx.session_id):
                state.stop_reason = StopReason.USER_INTERRUPT
                break

            should_stop, reason = stopper.should_stop(state)
            if should_stop:
                state.stop_reason = reason
                await self._event_bus.publish(Event(
                    signal=Signal.STOP_REQUESTED,
                    source="agent_loop", payload={"reason": reason.value if reason else "unknown"},
                    session_id=ctx.session_id,
                ))
                break

            # ── Tool activation ──
            self._activate_delayed_groups(state)

            step_start = time.perf_counter()

            # ── 1. Observe: build context ──
            step_idx = state.current_step
            await self._event_bus.publish(Event(
                signal=Signal.STEP_STARTING,
                source="agent_loop",
                payload={"step_index": step_idx},
                session_id=ctx.session_id,
            ))

            # 收集上下文 (memory + project via publish_and_collect)
            await self._event_bus.publish_and_collect(Event(
                signal=Signal.STEP_OBSERVED,
                source="agent_loop",
                payload={"query": ctx.task, "step_index": step_idx},
                session_id=ctx.session_id,
            ))
            memory_ctx = self._build_memory_ctx()

            sp_segments = build_system_prompt(
                self._config, state, self._registry, memory_ctx,
            )
            active_tools = self._registry.get_active_tool_defs(state.active_tool_groups)

            # ── 2. Plan: LLM call (streaming) ──
            try:
                final_response = None
                async for delta_text, maybe_response in self._llm.chat_stream(
                    messages=messages, tools=active_tools,
                    system_prompt=sp_segments if hasattr(sp_segments, 'segments') else sp_segments.assemble(),
                ):
                    if delta_text:
                        logger.info(delta_text)
                    if maybe_response is not None:
                        final_response = maybe_response
                if final_response is None:
                    raise RuntimeError("chat_stream did not yield a final response")
                response = final_response
            except Exception as exc:
                logger.error("LLM call failed: %s", exc)
                state.stop_reason = StopReason.ERROR
                await self._event_bus.publish(Event(
                    signal=Signal.STOP_ERROR,
                    source="agent_loop", payload={"error": str(exc)},
                    session_id=ctx.session_id,
                ))
                break

            await self._event_bus.publish(Event(
                signal=Signal.STEP_PLANNED,
                source="agent_loop",
                payload={"response_text": response.text or "", "tool_calls_count": len(response.tool_calls)},
                session_id=ctx.session_id,
            ))

            # ── Task done? ──
            if response.stop_reason and not response.tool_calls:
                state.stop_reason = StopReason.TASK_DONE
                break

            # ── 3. Act: execute tools ──
            tool_results = []
            if response.tool_calls:
                await self._event_bus.publish(Event(
                    signal=Signal.STEP_EXECUTING,
                    source="agent_loop",
                    payload={"tool_calls": [tc.name for tc in response.tool_calls]},
                    session_id=ctx.session_id,
                ))

                # 校验
                validated = [await self._validator.validate(c, state) for c in response.tool_calls]
                tool_results = await self._executor.execute(validated)

            # ── 4. Update ──
            step_latency = (time.perf_counter() - step_start) * 1000
            step = StepResult(
                step_index=step_idx,
                thought=response.text,
                tool_calls=response.tool_calls,
                tool_results=tool_results,
                token_usage=response.token_usage,
                latency_ms=step_latency,
            )
            state.add_step(step)
            telemetry.record_step(StepMetrics(
                step_index=step.step_index, latency_ms=step_latency,
                token_usage=response.token_usage, tool_count=len(response.tool_calls),
            ))

            # 更新消息历史
            self._update_messages(messages, response, tool_results)
            if response.text:
                cw.add_turn(ConversationTurn(
                    role="assistant", content=response.text,
                    token_count=cw.estimate_tokens(response.text),
                ))

            # 检查点保存
            if self._task_manager and step_idx % 5 == 0:
                self._task_manager.save_checkpoint(ctx.session_id, state)

            await self._event_bus.publish(Event(
                signal=Signal.STEP_COMPLETED,
                source="agent_loop",
                payload={"step_index": step_idx, "latency_ms": step_latency},
                session_id=ctx.session_id,
            ))

            # ── Context compression ──
            compress_level = self._compressor.should_compress(cw)
            if compress_level != CompressLevel.NONE:
                await self._event_bus.publish(Event(
                    signal=Signal.CONTEXT_COMPRESSING,
                    source="agent_loop",
                    payload={"level": compress_level.name},
                    session_id=ctx.session_id,
                ))
                result = await self._compressor.compress(cw, compress_level, task_description=ctx.task)
                if result.turns_after > 0:
                    messages = messages[:2] + cw.to_messages()
                    await self._event_bus.publish(Event(
                        signal=Signal.CONTEXT_COMPRESSED,
                        source="agent_loop",
                        payload={"turns_after": result.turns_after},
                        session_id=ctx.session_id,
                    ))

        await self._event_bus.publish(Event(
            signal=Signal.STOP_TASK_DONE,
            source="agent_loop",
            payload={"stop_reason": state.stop_reason.value if state.stop_reason else "unknown"},
            session_id=ctx.session_id,
        ))

        return state

    def _activate_delayed_groups(self, state: "TaskState") -> None:
        for group in ToolGroup:
            if group.value in state.active_tool_groups:
                continue
            if self._registry.should_activate_group(group, state.current_step):
                state.active_tool_groups.add(group.value)

    def _build_memory_ctx(self) -> str:
        if not self._memory_store:
            return ""
        keys = self._memory_store.list_keys()
        if not keys:
            return ""
        lines = [f"- {key}: {self._memory_store.get(key).value}" for key in keys[-20:]]
        return "\n".join(lines) if lines else ""

    @staticmethod
    def _update_messages(messages: list[dict], response: "LLMResponse", results: list) -> None:
        assistant_msg: dict = {"role": "assistant"}
        if response.text:
            assistant_msg["content"] = response.text
        if response.tool_calls:
            assistant_msg["tool_calls"] = [
                {"id": tc.id, "type": "function", "function": {"name": tc.name, "arguments": tc.arguments}}
                for tc in response.tool_calls
            ]
        messages.append(assistant_msg)
        for r in results:
            messages.append({
                "role": "tool",
                "tool_call_id": getattr(r, "tool_call_id", ""),
                "content": getattr(r, "output", "") or getattr(r, "error", ""),
            })
