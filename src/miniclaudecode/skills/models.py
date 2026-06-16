"""Skills 元数据模型 — v1: 提示注入, 无执行编排."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class SkillMetadata:
    """技能元数据.

    Skills 作为提示组织方式存在, 不进入 v1 执行核心。
    通过触发器关键词匹配决定是否注入到 system prompt。
    """

    name: str
    description: str
    version: str = "1.0"
    triggers: list[str] = field(default_factory=list)
    prompt_segments: list[str] = field(default_factory=list)
    tools_required: list[str] = field(default_factory=list)
    auto_load: bool = False
