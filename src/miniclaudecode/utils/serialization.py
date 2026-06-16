"""JSON 序列化辅助 — 紧凑输出、类型转换、SQLite 行适配."""

from __future__ import annotations

import json
from typing import Any


def json_dumps_compact(obj: Any) -> str:
    """紧凑 JSON 序列化 (无空格, 确保 ASCII, 排序键)."""
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def json_loads(s: str) -> Any:
    """反序列化 JSON 字符串."""
    return json.loads(s)


def to_json_row(obj: dict | list | None) -> str:
    """将 Python 对象转换为 SQLite TEXT 列可用的 JSON 字符串."""
    if obj is None:
        return "{}"
    return json_dumps_compact(obj)


def from_json_row(s: str | None) -> dict | list | None:
    """从 SQLite TEXT 列读取 JSON 字符串并解析."""
    if s is None:
        return None
    return json_loads(s)


def serialize_dataclass(obj: Any) -> dict:
    """将 dataclass 实例转为 dict (处理嵌套)."""
    if hasattr(obj, "__dataclass_fields__"):
        return {
            f: serialize_dataclass(getattr(obj, f))
            for f in obj.__dataclass_fields__
        }
    if isinstance(obj, list):
        return [serialize_dataclass(i) for i in obj]
    if isinstance(obj, dict):
        return {k: serialize_dataclass(v) for k, v in obj.items()}
    return obj
