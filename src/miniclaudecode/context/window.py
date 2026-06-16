"""对话窗口管理 — 维护最近 N 轮对话."""

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ConversationTurn:
    """单轮对话."""

    role: str          # user | assistant
    content: str | None = None
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    tool_results: list[dict[str, Any]] = field(default_factory=list)
    token_count: int = 0  # 估算 token 数


class ConversationWindow:
    """管理对话滑动窗口."""

    def __init__(self, max_tokens: int = 128_000) -> None:
        self._max_tokens = max_tokens
        self._turns: list[ConversationTurn] = []

    def add_turn(self, turn: ConversationTurn) -> None:
        """添加一轮对话."""
        self._turns.append(turn)

    @property
    def total_tokens(self) -> int:
        return sum(t.token_count for t in self._turns)

    @property
    def turns(self) -> list[ConversationTurn]:
        return list(self._turns)

    def estimate_tokens(self, text: str) -> int:
        """粗略估算 token 数 (4 字符 ≈ 1 token)."""
        return max(1, len(text) // 4)

    def to_messages(self) -> list[dict[str, object]]:
        """转换为 API messages 格式."""
        msgs: list[dict[str, object]] = []
        for turn in self._turns:
            msg: dict[str, object] = {"role": turn.role}
            if turn.content:
                msg["content"] = turn.content
            if turn.tool_calls:
                msg["tool_calls"] = turn.tool_calls
            msgs.append(msg)
        return msgs
