"""Git status tool."""

import subprocess

from ..base import SideEffect, Tool, ToolDef, ToolGroup
from ...core.state import ToolCall, ToolResult


class GitStatusTool(Tool):
    """查看 git 工作区状态."""

    def __init__(self) -> None:
        super().__init__(ToolDef(
            name="git_status",
            description="Show the working tree status (git status --short).",
            parameters={},
            required=[],
            group=ToolGroup.GIT,
            side_effect=SideEffect.EXTERNAL,
            activation_round=5,
        ))

    async def execute(self, call: ToolCall) -> ToolResult:
        return _run_git(["status", "--short", "--branch"])


def _run_git(args: list[str], timeout: float = 30.0) -> ToolResult:
    try:
        proc = subprocess.run(
            ["git", *args],
            capture_output=True, text=True, timeout=timeout,
        )
        success = proc.returncode == 0
        return ToolResult(
            tool_call_id="", name="git",
            success=success,
            output=proc.stdout.strip() or "(no output)",
            error=proc.stderr.strip() if not success else None,
        )
    except FileNotFoundError:
        return ToolResult(
            tool_call_id="", name="git",
            success=False, error="git not found on system.",
        )
    except subprocess.TimeoutExpired:
        return ToolResult(
            tool_call_id="", name="git",
            success=False, error="git command timed out.",
        )
