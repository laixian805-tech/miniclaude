"""Prompt Cache 管理 — 结构化 system prompt + ephemeral 标记.

Anthropic API: 标记 cache_control: {"type": "ephemeral"} 在前 4 个 cacheable 段.
OpenAI API: 不支持 prompt cache; 该模块对 OpenAI 透明.

注意: PromptCacheManager 当前未接入主链路。
缓存标记功能由 planner.SystemPromptSegments + anthropic._build_system_blocks 直接实现。
保留此类供未来可能的独立缓存管理器使用.
"""

from dataclasses import dataclass, field


@dataclass
class CacheSegment:
    """单个 prompt 段."""

    content: str
    cacheable: bool = False
    cache_control: dict[str, str] | None = None

    def __post_init__(self) -> None:
        if self.cacheable and self.cache_control is None:
            self.cache_control = {"type": "ephemeral"}


@dataclass
class PromptCacheManager:
    """管理结构化 system prompt 的缓存标记."""

    segments: list[CacheSegment] = field(default_factory=list)

    # 固定段名称 (前 3 段标记 cacheable)
    FIXED_SEGMENTS: tuple[str, ...] = ("role", "tools_brief", "permissions")

    def add(self, name: str, content: str) -> None:
        """添加一个 prompt 段."""
        cacheable = name in self.FIXED_SEGMENTS
        self.segments.append(CacheSegment(content=content, cacheable=cacheable))

    def assemble_text(self) -> str:
        """拼接为纯文本 (给 OpenAI / 无缓存场景)."""
        return "\n\n".join(s.content for s in self.segments)

    def assemble_anthropic(self) -> list[dict[str, object]]:
        """构建 Anthropic 格式的 system prompt 块列表."""
        blocks: list[dict[str, object]] = []
        for seg in self.segments:
            block: dict[str, object] = {
                "type": "text",
                "text": seg.content,
            }
            if seg.cache_control:
                block["cache_control"] = seg.cache_control
            blocks.append(block)
        return blocks
