"""Git commit tool."""

import subprocess

from ..base import SideEffect, Tool, ToolDef, ToolGroup
from ...core.state import ToolCall, ToolResult


class GitCommitTool(Tool):
    """创建 git commit."""

    def __init__(self) -> None:
        super().__init__(ToolDef(
            name="git_commit",
            description="Create a git commit with the given message. Adds all changes by default.",
            parameters={
                "message": {
                    "type": "string",
                    "description": "Commit message.",
                },
                "files": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Specific files to add (optional, defaults to all).",
                },
            },
            required=["message"],
            group=ToolGroup.GIT,
            side_effect=SideEffect.EXTERNAL,
            activation_round=5,
            needs_confirm=True,
        ))

    async def execute(self, call: ToolCall) -> ToolResult:
        message = str(call.arguments.get("message", ""))
        files = call.arguments.get("files")

        if not message.strip():
            return ToolResult(
                tool_call_id=call.id, name=call.name,
                success=False, error="Commit message is required.",
            )

        # Stage
        try:
            if files and isinstance(files, list):
                subprocess.run(
                    ["git", "add", *[str(f) for f in files]],
                    capture_output=True, text=True, check=True, timeout=30,
                )
            else:
                subprocess.run(
                    ["git", "add", "-A"],
                    capture_output=True, text=True, check=True, timeout=30,
                )
        except subprocess.CalledProcessError as exc:
            return ToolResult(
                tool_call_id=call.id, name=call.name,
                success=False, error=f"git add failed: {exc.stderr}",
            )

        # Commit
        try:
            proc = subprocess.run(
                ["git", "commit", "-m", message],
                capture_output=True, text=True, timeout=30,
            )
        except subprocess.TimeoutExpired:
            return ToolResult(
                tool_call_id=call.id, name=call.name,
                success=False, error="git commit timed out.",
            )

        success = proc.returncode == 0
        return ToolResult(
            tool_call_id=call.id, name=call.name,
            success=success,
            output=proc.stdout.strip() or "Commit created.",
            error=proc.stderr.strip() if not success else None,
        )
