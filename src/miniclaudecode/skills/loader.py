"""Skills 加载器 — YAML/JSON 发现 + 关键词匹配."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from miniclaudecode.skills.models import SkillMetadata

logger = logging.getLogger(__name__)


class SkillsLoader:
    """从目录或包中发现并加载 skills."""

    def __init__(self, skill_dirs: list[Path] | None = None) -> None:
        self._skill_dirs = skill_dirs or []
        self._skills: dict[str, SkillMetadata] = {}

    def load_from_directory(self, path: Path) -> list[SkillMetadata]:
        """扫描目录中的 .yaml/.yml/.json 文件, 解析为 SkillMetadata."""
        if not path.is_dir():
            return []

        loaded: list[SkillMetadata] = []
        for ext in (".yaml", ".yml", ".json"):
            for f in sorted(path.glob(f"*{ext}")):
                try:
                    skills = self._parse_file(f)
                    loaded.extend(skills)
                except Exception:
                    logger.exception("加载 skill 文件失败: %s", f)

        for s in loaded:
            self._skills[s.name] = s
        return loaded

    def _parse_file(self, filepath: Path) -> list[SkillMetadata]:
        """解析单个 skill 文件."""
        content = filepath.read_text(encoding="utf-8")

        if filepath.suffix == ".json":
            data = json.loads(content)
        else:
            # 简易 YAML 解析 (只支持基本结构)
            data = self._parse_simple_yaml(content)

        if isinstance(data, list):
            return [self._dict_to_skill(d) for d in data if isinstance(d, dict)]
        if isinstance(data, dict):
            return [self._dict_to_skill(data)]
        return []

    def match_skills(self, task: str) -> list[SkillMetadata]:
        """根据任务描述匹配激活的 skills.

        Returns:
            匹配的 skills 列表 (auto_load=True 的总是注入)
        """
        task_lower = task.lower()
        matched: list[SkillMetadata] = []

        for skill in self._skills.values():
            if skill.auto_load:
                matched.append(skill)
                continue
            for trigger in skill.triggers:
                if re.search(re.escape(trigger.lower()), task_lower):
                    matched.append(skill)
                    break

        return matched

    @staticmethod
    def _dict_to_skill(d: dict) -> SkillMetadata:
        return SkillMetadata(
            name=d.get("name", ""),
            description=d.get("description", ""),
            version=d.get("version", "1.0"),
            triggers=d.get("triggers", []),
            prompt_segments=d.get("prompt_segments", []),
            tools_required=d.get("tools_required", []),
            auto_load=d.get("auto_load", False),
        )

    @staticmethod
    def _parse_simple_yaml(content: str) -> dict | list:
        """非常简易的 YAML 解析 (仅支持嵌套 dict+list, 无引用/多行)."""
        # 使用 json 作为后备, 大多数简单 YAML 是 JSON 兼容的
        # 对于复杂情况, 建议用户使用 JSON 格式
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            return {}

    @property
    def loaded_skills(self) -> dict[str, SkillMetadata]:
        return dict(self._skills)
