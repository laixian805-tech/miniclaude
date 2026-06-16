"""Benchmark: 工具延迟激活节省的 schema token 数量.

对比场景:
  Full:  所有 14 个工具 schema 都传给 LLM
  Read:  仅 read 组 (5 个工具) — 延迟激活的前 5 轮

按 Anthropic 格式 (JSON Schema) 计算实际 token 开销.
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from miniclaudecode.tools.registry import ToolRegistry, ToolGroup
from miniclaudecode.tools.read.read_file import ReadFileTool
from miniclaudecode.tools.read.list_dir import ListDirTool
from miniclaudecode.tools.read.search_content import SearchContentTool
from miniclaudecode.tools.read.glob_match import GlobMatchTool
from miniclaudecode.tools.read.web_search import WebSearchTool
from miniclaudecode.tools.edit.write_file import WriteFileTool
from miniclaudecode.tools.edit.apply_patch import ApplyPatchTool
from miniclaudecode.tools.shell.bash_exec import BashExecTool
from miniclaudecode.tools.git.git_status import GitStatusTool
from miniclaudecode.tools.git.git_diff import GitDiffTool
from miniclaudecode.tools.git.git_commit import GitCommitTool
from miniclaudecode.tools.git.git_branch import GitBranchTool
from miniclaudecode.tools.meta.task import TaskTool
from miniclaudecode.tools.meta.memory import MemoryTool


def estimate_tokens(text: str) -> int:
    """粗略估算 token 数: ~4 字符 ≈ 1 token (适用于英文)."""
    return max(1, len(text) // 4)


def anthropic_tool_schema(name: str, description: str, parameters: dict) -> dict:
    """Anthropic API 格式的 tool schema."""
    return {
        "name": name,
        "description": description,
        "input_schema": {
            "type": "object",
            "properties": parameters.get("properties", {}),
            "required": parameters.get("required", []),
        },
    }


def main():
    # 注册全部 14 个工具
    reg = ToolRegistry()
    reg.register(ReadFileTool())
    reg.register(ListDirTool())
    reg.register(SearchContentTool())
    reg.register(GlobMatchTool())
    reg.register(WebSearchTool())
    reg.register(WriteFileTool())
    reg.register(ApplyPatchTool())
    reg.register(BashExecTool())
    reg.register(GitStatusTool())
    reg.register(GitDiffTool())
    reg.register(GitCommitTool())
    reg.register(GitBranchTool())
    reg.register(TaskTool())
    reg.register(MemoryTool())

    # ── 分组统计 ──
    active_groups = {
        ToolGroup.READ.value,
        ToolGroup.EDIT.value,
        ToolGroup.SHELL.value,
        ToolGroup.GIT.value,
        ToolGroup.META.value,
    }
    read_only_groups = {ToolGroup.READ.value}

    all_defs = reg.get_active_tool_defs(active_groups)
    read_defs = reg.get_active_tool_defs(read_only_groups)

    # 生成 Anthropic 格式 schema，计算 JSON 字符串长度
    all_schemas_json = json.dumps(
        [anthropic_tool_schema(d.name, d.description, d.parameters) for d in all_defs],
        ensure_ascii=False,
    )
    read_schemas_json = json.dumps(
        [anthropic_tool_schema(d.name, d.description, d.parameters) for d in read_defs],
        ensure_ascii=False,
    )

    all_tokens = estimate_tokens(all_schemas_json)
    read_tokens = estimate_tokens(read_schemas_json)
    saved = all_tokens - read_tokens
    saved_pct = saved / all_tokens * 100

    # 分工具组明细
    group_details: dict[str, tuple[int, int]] = {}
    for group in ToolGroup:
        group_defs = reg.get_active_tool_defs({group.value})
        if not group_defs:
            continue
        group_json = json.dumps(
            [anthropic_tool_schema(d.name, d.description, d.parameters) for d in group_defs],
            ensure_ascii=False,
        )
        group_details[group.value] = (len(group_defs), estimate_tokens(group_json))

    print("=" * 60)
    print("  Schema Token 节省 — 工具延迟激活")
    print("=" * 60)
    print()
    print(f"  Total tools: {len(all_defs)}")
    print(f"  Read group (always active): {len(read_defs)}")
    print(f"  Delayed (round 5+): {len(all_defs) - len(read_defs)}")
    print()
    print(f"  Full schema tokens (all groups): ~{all_tokens:,}")
    print(f"  Read-only tokens (first 5 rounds): ~{read_tokens:,}")
    print(f"  Saved per round: ~{saved:,} tokens ({saved_pct:.0f}%)")
    print(f"  Saved over 5 rounds: ~{saved * 5:,} tokens")
    print()
    print("  Per-group breakdown:")
    print(f"  {'Group':<8} {'Tools':>6} {'Tokens':>8} {'Delayed?':>9}")
    delayed_groups = {ToolGroup.EDIT.value, ToolGroup.SHELL.value, ToolGroup.GIT.value}
    for gname, (n_tools, n_tokens) in group_details.items():
        delayed = "YES" if gname in delayed_groups else "no"
        print(f"  {gname:<8} {n_tools:>6} {n_tokens:>8,} {delayed:>9}")

    print()
    print(f"  ✅ Per-round savings: ~{saved:,} schema tokens")
    print(f"  ✅ Savings over 5 read-only rounds: ~{saved * 5:,} tokens")
    print()

    return saved


if __name__ == "__main__":
    saved = main()
    # 验证: 节省量应 > 200 tokens/轮 (9 个延迟工具至少 200 tokens)
    assert saved >= 200, f"Expected >= 200 token savings, got {saved}"
    print(f"  ✅ Benchmark passed: {saved:,} tokens saved per round")
