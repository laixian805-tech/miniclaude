"""Diff 生成与展示."""

import difflib


def unified_diff(original: str, modified: str, filename: str, context: int = 3) -> str:
    """生成 unified diff."""
    orig_lines = original.splitlines(keepends=True)
    mod_lines = modified.splitlines(keepends=True)
    diff = difflib.unified_diff(
        orig_lines, mod_lines,
        fromfile=f"a/{filename}", tofile=f"b/{filename}",
        n=context,
    )
    return "".join(diff)


def render_diff(diff_text: str) -> str:
    """为 Rich 渲染格式化 diff (返回原始文本，由 Rich Panel 显示)."""
    return diff_text
