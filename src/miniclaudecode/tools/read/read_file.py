"""Read file tool."""

import os
from typing import TYPE_CHECKING

from ...core.state import ToolCall, ToolResult
from ..base import SideEffect, Tool, ToolDef, ToolGroup

if TYPE_CHECKING:
    from ...filesystem.path_resolver import PathResolver


class ReadFileTool(Tool):
    """读取文件内容."""

    def __init__(
        self,
        on_read: object = None,
        path_resolver: "PathResolver | None" = None,
    ) -> None:
        # on_read: optional callback(validator) to record reads
        self._on_read = on_read
        self._path_resolver = path_resolver
        super().__init__(ToolDef(
            name="read_file",
            description="Read the contents of a file at the given path.",
            parameters={
                "file_path": {
                    "type": "string",
                    "description": "Absolute path to the file to read.",
                },
                "offset": {
                    "type": "integer",
                    "description": "Line number to start reading from (optional).",
                },
                "limit": {
                    "type": "integer",
                    "description": "Maximum number of lines to read (optional).",
                },
            },
            required=["file_path"],
            group=ToolGroup.READ,
            side_effect=SideEffect.PURE,
        ))

    async def execute(self, call: ToolCall) -> ToolResult:
        file_path = str(call.arguments.get("file_path", ""))
        offset = call.arguments.get("offset")
        limit = call.arguments.get("limit")

        if self._path_resolver:
            from ...filesystem.path_resolver import AccessType
            resolved = self._path_resolver.resolve(file_path, AccessType.READ)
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

        try:
            with open(abs_path, encoding="utf-8", errors="replace") as f:
                raw_content = f.read()
        except FileNotFoundError:
            return ToolResult(
                tool_call_id=call.id,
                name=call.name,
                success=False,
                error=f"File not found: {abs_path}",
            )
        except PermissionError:
            return ToolResult(
                tool_call_id=call.id,
                name=call.name,
                success=False,
                error=f"Permission denied: {abs_path}",
            )
        except OSError as exc:
            return ToolResult(
                tool_call_id=call.id,
                name=call.name,
                success=False,
                error=f"IO error: {exc}",
            )

        # ── 记录读取到 validator (read-before-edit 校验) ──
        if self._on_read is not None and hasattr(self._on_read, "record_read_content"):
            self._on_read.record_read_content(abs_path, raw_content)

        # Split into lines for offset/limit processing
        lines = raw_content.splitlines(keepends=False)

        if offset is not None:
            start = max(0, int(offset) - 1)
            lines = lines[start:]
        if limit is not None:
            lines = lines[:int(limit)]

        # Line-numbered output (matching cat -n style)
        output_parts: list[str] = []
        start_num = (int(offset) if offset else 1)
        for i, line in enumerate(lines):
            output_parts.append(f"{start_num + i}\t{line.rstrip()}")

        return ToolResult(
            tool_call_id=call.id,
            name=call.name,
            success=True,
            output="\n".join(output_parts),
        )
