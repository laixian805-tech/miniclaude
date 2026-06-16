"""Write file tool."""

import os
from typing import TYPE_CHECKING

from ...core.state import ToolCall, ToolResult
from ..base import SideEffect, Tool, ToolDef, ToolGroup

if TYPE_CHECKING:
    from ...filesystem.path_resolver import PathResolver


class WriteFileTool(Tool):
    """创建或覆盖文件."""

    def __init__(self, path_resolver: "PathResolver | None" = None) -> None:
        self._path_resolver = path_resolver
        super().__init__(ToolDef(
            name="write_file",
            description="Create a new file or overwrite an existing file with the given content.",
            parameters={
                "file_path": {
                    "type": "string",
                    "description": "Absolute path to the file to write.",
                },
                "content": {
                    "type": "string",
                    "description": "The full content to write to the file.",
                },
            },
            required=["file_path", "content"],
            group=ToolGroup.EDIT,
            side_effect=SideEffect.MUTATING,
            activation_round=5,
            needs_confirm=True,
        ))

    async def execute(self, call: ToolCall) -> ToolResult:
        # Check for pre-validation error
        if "__validation_error__" in call.arguments:
            return ToolResult(
                tool_call_id=call.id, name=call.name,
                success=False, error=str(call.arguments["__validation_error__"]),
            )

        file_path = str(call.arguments.get("file_path", ""))
        content = str(call.arguments.get("content", ""))

        if not file_path:
            return ToolResult(
                tool_call_id=call.id, name=call.name,
                success=False, error="file_path is required",
            )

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

        # Ensure parent directory exists
        parent = os.path.dirname(abs_path)
        if parent and not os.path.isdir(parent):
            try:
                os.makedirs(parent, exist_ok=True)
            except OSError as exc:
                return ToolResult(
                    tool_call_id=call.id, name=call.name,
                    success=False, error=f"Cannot create parent directory: {exc}",
                )

        try:
            with open(abs_path, "w", encoding="utf-8") as f:
                f.write(content)
        except OSError as exc:
            return ToolResult(
                tool_call_id=call.id, name=call.name,
                success=False, error=f"Write failed: {exc}",
            )

        line_count = content.count("\n") + (1 if content else 0)
        return ToolResult(
            tool_call_id=call.id, name=call.name,
            success=True,
            output=f"Wrote {len(content)} bytes ({line_count} lines) to {abs_path}",
        )
