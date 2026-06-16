"""Git branch tool."""

import subprocess

from ..base import SideEffect, Tool, ToolDef, ToolGroup
from ...core.state import ToolCall, ToolResult


class GitBranchTool(Tool):
    """管理 git 分支."""

    def __init__(self) -> None:
        super().__init__(ToolDef(
            name="git_branch",
            description="List, create, or switch git branches.",
            parameters={
                "action": {
                    "type": "string",
                    "enum": ["list", "create", "switch"],
                    "description": "Action: 'list' (default), 'create' new branch, or 'switch' to a branch.",
                },
                "name": {
                    "type": "string",
                    "description": "Branch name (required for create/switch).",
                },
            },
            required=[],
            group=ToolGroup.GIT,
            side_effect=SideEffect.EXTERNAL,
            activation_round=5,
            needs_confirm=False,
        ))

    async def execute(self, call: ToolCall) -> ToolResult:
        action = str(call.arguments.get("action", "list"))
        name = call.arguments.get("name")

        if action == "list":
            return self._list_branches(call.id)
        elif action == "create":
            if not name:
                return ToolResult(tool_call_id=call.id, name=call.name,
                                  success=False, error="Branch name required for create.")
            return self._create_branch(str(name), call.id)
        elif action == "switch":
            if not name:
                return ToolResult(tool_call_id=call.id, name=call.name,
                                  success=False, error="Branch name required for switch.")
            return self._switch_branch(str(name), call.id)
        else:
            return ToolResult(tool_call_id=call.id, name=call.name,
                              success=False, error=f"Unknown action: {action}")

    def _list_branches(self, call_id: str) -> ToolResult:
        try:
            proc = subprocess.run(
                ["git", "branch", "--list"],
                capture_output=True, text=True, timeout=10,
            )
            return ToolResult(
                tool_call_id=call_id, name="git_branch",
                success=True,
                output=proc.stdout.strip() or "(no branches)",
            )
        except FileNotFoundError:
            return ToolResult(tool_call_id=call_id, name="git_branch",
                              success=False, error="git not found.")

    def _create_branch(self, name: str, call_id: str) -> ToolResult:
        try:
            proc = subprocess.run(
                ["git", "checkout", "-b", name],
                capture_output=True, text=True, timeout=10,
            )
            return ToolResult(
                tool_call_id=call_id, name="git_branch",
                success=proc.returncode == 0,
                output=proc.stdout.strip() or f"Created branch: {name}",
                error=proc.stderr.strip() if proc.returncode != 0 else None,
            )
        except FileNotFoundError:
            return ToolResult(tool_call_id=call_id, name="git_branch",
                              success=False, error="git not found.")

    def _switch_branch(self, name: str, call_id: str) -> ToolResult:
        try:
            proc = subprocess.run(
                ["git", "checkout", name],
                capture_output=True, text=True, timeout=10,
            )
            return ToolResult(
                tool_call_id=call_id, name="git_branch",
                success=proc.returncode == 0,
                output=proc.stdout.strip() or f"Switched to: {name}",
                error=proc.stderr.strip() if proc.returncode != 0 else None,
            )
        except FileNotFoundError:
            return ToolResult(tool_call_id=call_id, name="git_branch",
                              success=False, error="git not found.")
