"""Git diff tool."""

import subprocess
import uuid

from ..base import SideEffect, Tool, ToolDef, ToolGroup
from ...core.state import ToolCall, ToolResult


class GitDiffTool(Tool):
    """查看 git diff."""

    def __init__(self) -> None:
        super().__init__(ToolDef(
            name="git_diff",
            description="Show changes (git diff). Use --staged for staged changes.",
            parameters={
                "staged": {
                    "type": "boolean",
                    "description": "Show staged changes instead of working tree (default: false).",
                },
            },
            required=[],
            group=ToolGroup.GIT,
            side_effect=SideEffect.EXTERNAL,
            activation_round=5,
        ))

    async def execute(self, call: ToolCall) -> ToolResult:
        staged = bool(call.arguments.get("staged", False))
        args = ["diff"]
        if staged:
            args.append("--staged")
        return _git_run(args, call.id)


def _git_run(args: list[str], call_id: str = "", timeout: float = 30.0) -> ToolResult:
    """Run a git command subprocess."""
    try:
        proc = subprocess.run(
            ["git", *args],
            capture_output=True, text=True, timeout=timeout,
        )
        success = proc.returncode == 0
        return ToolResult(
            tool_call_id=call_id, name="git",
            success=success,
            output=proc.stdout.strip() or "(no output)",
            error=proc.stderr.strip() if not success else None,
        )
    except FileNotFoundError:
        return ToolResult(tool_call_id=call_id, name="git", success=False, error="git not found.")
    except subprocess.TimeoutExpired:
        return ToolResult(tool_call_id=call_id, name="git", success=False, error="git command timed out.")
