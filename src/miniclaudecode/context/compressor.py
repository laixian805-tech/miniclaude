"""4 级上下文压缩 — 50/70/85/95 预算阈值."""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from ..utils.logging import get_logger
from .window import ConversationTurn, ConversationWindow

logger = get_logger()


class CompressLevel(Enum):
    NONE = 0       # 无需压缩
    STALE_SNIP = 1  # 50% — 删除 stale tool 输出
    MICROCOMPACT = 2  # 70% — LLM 摘要早期对话
    AUTO_COMPACT = 3   # 85% — 激进摘要 + 删除中间步骤
    HARD_TRUNCATE = 4  # 95% — 仅保留任务定义 + 最近 3 轮


@dataclass
class CompressResult:
    level: CompressLevel
    turns_before: int
    turns_after: int
    tokens_saved: int


class ContextCompressor:
    """4 级上下文压缩器."""

    THRESHOLDS: dict[CompressLevel, float] = {
        CompressLevel.STALE_SNIP: 0.50,
        CompressLevel.MICROCOMPACT: 0.70,
        CompressLevel.AUTO_COMPACT: 0.85,
        CompressLevel.HARD_TRUNCATE: 0.95,
    }

    def __init__(self, budget_tokens: int = 128_000) -> None:
        self._budget = budget_tokens

    def should_compress(self, window: ConversationWindow) -> CompressLevel:
        """判断是否需要压缩，返回需要的压缩级别."""
        if not window.turns:
            return CompressLevel.NONE

        usage_ratio = window.total_tokens / self._budget

        for level in (CompressLevel.HARD_TRUNCATE, CompressLevel.AUTO_COMPACT,
                      CompressLevel.MICROCOMPACT, CompressLevel.STALE_SNIP):
            if usage_ratio >= self.THRESHOLDS[level]:
                return level
        return CompressLevel.NONE

    async def compress(
        self,
        window: ConversationWindow,
        level: CompressLevel,
        task_description: str = "",
        llm_summarizer: object = None,
    ) -> CompressResult:
        """执行压缩."""
        turns_before = len(window.turns)
        tokens_before = window.total_tokens

        if level == CompressLevel.STALE_SNIP:
            self._stale_snip(window)
        elif level == CompressLevel.MICROCOMPACT:
            await self._microcompact(window, task_description, llm_summarizer)
        elif level == CompressLevel.AUTO_COMPACT:
            await self._auto_compact(window, task_description, llm_summarizer)
        elif level == CompressLevel.HARD_TRUNCATE:
            self._hard_truncate(window, task_description)
        elif level == CompressLevel.NONE:
            pass

        tokens_after = window.total_tokens
        result = CompressResult(
            level=level,
            turns_before=turns_before,
            turns_after=len(window.turns),
            tokens_saved=tokens_before - tokens_after,
        )
        logger.info(
            f"Compression [{level.name}]: "
            f"{turns_before}→{result.turns_after} turns, "
            f"Saved {result.tokens_saved:,} tokens"
        )
        return result

    def _stale_snip(self, window: ConversationWindow) -> None:
        """删除非决策相关的 tool 输出 (简化: 保留最近 20 轮)."""
        if len(window._turns) > 40:
            # 保留最近 20 轮 user/assistant 交互
            window._turns = window._turns[-20:]

    async def _microcompact(
        self,
        window: ConversationWindow,
        task: str,
        summarizer: object,
    ) -> None:
        """LLM 摘要早期 50% 对话."""
        if len(window._turns) < 10:
            return

        mid = len(window._turns) // 2
        early = window._turns[:mid]
        recent = window._turns[mid:]

        summary_text = await self._summarize_turns(early, task, summarizer)
        summary_turn = ConversationTurn(
            role="user",
            content=summary_text,
            token_count=window.estimate_tokens(summary_text),
        )
        window._turns = [summary_turn] + recent

    async def _auto_compact(
        self,
        window: ConversationWindow,
        task: str,
        summarizer: object,
    ) -> None:
        """激进摘要 — 仅保留任务定义 + 最近 5 轮 + 摘要."""
        if len(window._turns) < 8:
            return

        recent = window._turns[-5:]
        older = window._turns[:-5]

        summary_text = await self._summarize_turns(older, task, summarizer)
        summary_turn = ConversationTurn(
            role="user",
            content=summary_text,
            token_count=window.estimate_tokens(summary_text),
        )
        window._turns = [summary_turn] + recent

    def _hard_truncate(self, window: ConversationWindow, task: str) -> None:
        """硬截断 — 仅保留任务定义 + 最近 3 轮."""
        recent = window._turns[-3:] if len(window._turns) >= 3 else window._turns
        task_turn = ConversationTurn(
            role="user",
            content=f"Task: {task}",
            token_count=window.estimate_tokens(task),
        )
        window._turns = [task_turn] + recent

    async def _summarize_turns(
        self,
        turns: list[ConversationTurn],
        task: str,
        summarizer: object,
    ) -> str:
        """调用 LLM 生成对话摘要，失败时回退到占位文本."""
        if not summarizer or not hasattr(summarizer, 'chat'):
            return f"[Earlier conversation summarized: {len(turns)} turns about '{task[:100]}']"

        # 构建待摘要的对话文本
        dialog_parts: list[str] = []
        for t in turns[:20]:  # 最多摘要最近 20 轮
            role = t.role or "unknown"
            content = t.content[:500] if t.content else ""
            dialog_parts.append(f"[{role}]: {content}")
        dialog_text = "\n".join(dialog_parts)

        prompt = (
            f"Summarize the following conversation about '{task}'. "
            f"Include key decisions, file changes, errors encountered and their fixes. "
            f"Be concise (max 3-4 sentences).\n\n{dialog_text}"
        )

        try:
            response = await summarizer.chat(
                messages=[{"role": "user", "content": prompt}],
                tools=[],
                system_prompt=(
                    "You are a conversation summarizer. "
                    "Output only the summary, no preamble."
                ),
            )
            if response and response.text:
                logger.debug(f"LLM summary generated: {len(response.text)} chars")
                return f"[Summary of {len(turns)} turns]: {response.text.strip()}"
        except Exception as exc:
            logger.warning(f"LLM summarization failed, using placeholder: {exc}")

        return f"[Earlier conversation summarized: {len(turns)} turns about '{task[:100]}']"
