"""Apply patch tool."""

import os
import subprocess
import tempfile
from typing import TYPE_CHECKING

from ...core.state import ToolCall, ToolResult
from ..base import SideEffect, Tool, ToolDef, ToolGroup

if TYPE_CHECKING:
    from ...filesystem.path_resolver import PathResolver


class ApplyPatchTool(Tool):
    """应用 unified diff patch."""

    def __init__(self, path_resolver: "PathResolver | None" = None) -> None:
        self._path_resolver = path_resolver
        super().__init__(ToolDef(
            name="apply_patch",
            description="Apply a unified diff patch to a file.",
            parameters={
                "file_path": {
                    "type": "string",
                    "description": "Absolute path to the file to patch.",
                },
                "diff": {
                    "type": "string",
                    "description": "Unified diff content to apply.",
                },
            },
            required=["file_path", "diff"],
            group=ToolGroup.EDIT,
            side_effect=SideEffect.MUTATING,
            activation_round=5,
            needs_confirm=True,
        ))

    async def execute(self, call: ToolCall) -> ToolResult:
        if "__validation_error__" in call.arguments:
            return ToolResult(
                tool_call_id=call.id, name=call.name,
                success=False, error=str(call.arguments["__validation_error__"]),
            )

        file_path = str(call.arguments.get("file_path", ""))
        diff_content = str(call.arguments.get("diff", ""))

        if self._path_resolver:
            from ...filesystem.path_resolver import AccessType
            resolved = self._path_resolver.resolve(file_path, AccessType.WRITE)
            if not resolved.access_granted:
                return ToolResult(
                    tool_call_id=call.id,
                    name=call.name,
                    success=False,
                    error=f"Path access denied: {resolved.deny_reason}",
                )
            abs_path = str(resolved.absolute)
        else:
            abs_path = os.path.abspath(file_path)

        # Write diff to temp file, apply with patch command
        with tempfile.NamedTemporaryFile(mode="w", suffix=".diff", delete=False) as tmp:
            tmp.write(diff_content)
            diff_path = tmp.name

        try:
            proc = subprocess.run(
                ["patch", "-u", abs_path, diff_path],
                capture_output=True, text=True, timeout=30,
            )
            if proc.returncode != 0:
                return ToolResult(
                    tool_call_id=call.id, name=call.name,
                    success=False,
                    error=f"Patch failed (exit {proc.returncode}):\n{proc.stderr}",
                )
            return ToolResult(
                tool_call_id=call.id, name=call.name,
                success=True,
                output=f"Patch applied to {abs_path}\n{proc.stdout}",
            )
        except FileNotFoundError:
            return ToolResult(
                tool_call_id=call.id, name=call.name,
                success=False, error="'patch' command not found on system.",
            )
        finally:
            if os.path.exists(diff_path):
                os.unlink(diff_path)
