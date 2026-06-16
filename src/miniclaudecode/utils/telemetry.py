"""用量统计 (token/cost/latency)."""

import time
from dataclasses import dataclass, field


@dataclass
class TokenUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0

    @property
    def total(self) -> int:
        return self.input_tokens + self.output_tokens

    def add(self, other: "TokenUsage") -> "TokenUsage":
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.cache_read_tokens += other.cache_read_tokens
        self.cache_write_tokens += other.cache_write_tokens
        return self


@dataclass
class StepMetrics:
    step_index: int
    latency_ms: float
    token_usage: TokenUsage
    tool_count: int


@dataclass
class SessionTelemetry:
    session_id: str
    start_time: float = field(default_factory=time.time)
    steps: list[StepMetrics] = field(default_factory=list)
    total_tokens: TokenUsage = field(default_factory=TokenUsage)

    def record_step(self, metrics: StepMetrics) -> None:
        self.steps.append(metrics)
        self.total_tokens.add(metrics.token_usage)

    @property
    def elapsed_seconds(self) -> float:
        return time.time() - self.start_time

    @property
    def total_cost_usd(self) -> float:
        """估算 cost (Anthropic 标准定价)."""
        input_cost = self.total_tokens.input_tokens * 3.0 / 1_000_000
        output_cost = self.total_tokens.output_tokens * 15.0 / 1_000_000
        cache_write_cost = self.total_tokens.cache_write_tokens * 3.75 / 1_000_000
        cache_read_cost = self.total_tokens.cache_read_tokens * 0.30 / 1_000_000
        return input_cost + output_cost + cache_write_cost + cache_read_cost

    def summary(self) -> str:
        return (
            f"Steps: {len(self.steps)} | "
            f"Time: {self.elapsed_seconds:.1f}s | "
            f"Tokens: {self.total_tokens.total:,} "
            f"(in: {self.total_tokens.input_tokens:,}, out: {self.total_tokens.output_tokens:,}) | "
            f"Cost: ${self.total_cost_usd:.4f}"
        )
