"""Glob file matching tool."""

import os
from glob import glob as glob_match
from typing import TYPE_CHECKING

from ...core.state import ToolCall, ToolResult
from ..base import SideEffect, Tool, ToolDef, ToolGroup

if TYPE_CHECKING:
    from ...filesystem.path_resolver import PathResolver


class GlobMatchTool(Tool):
    """Glob 文件匹配."""

    def __init__(self, path_resolver: "PathResolver | None" = None) -> None:
        self._path_resolver = path_resolver
        super().__init__(ToolDef(
            name="glob_match",
            description=(
                "Find files matching a glob pattern. "
                "Returns file paths sorted by modification time."
            ),
            parameters={
                "pattern": {
                    "type": "string",
                    "description": "Glob pattern (e.g. '**/*.py', 'src/**/*.ts').",
                },
                "path": {
                    "type": "string",
                    "description": "Base directory for the search (default: current directory).",
                },
            },
            required=["pattern"],
            group=ToolGroup.READ,
            side_effect=SideEffect.PURE,
        ))

    async def execute(self, call: ToolCall) -> ToolResult:
        pattern = str(call.arguments["pattern"])
        base_path = str(call.arguments.get("path", "."))

        if self._path_resolver:
            from ...filesystem.path_resolver import AccessType
            resolved = self._path_resolver.resolve(base_path, AccessType.READ)
            if not resolved.access_granted:
                return ToolResult(
                    tool_call_id=call.id,
                    name=call.name,
                    success=False,
                    error=f"Path access denied: {resolved.deny_reason}",
                )
            search_path = os.path.join(str(resolved.absolute), pattern)
        else:
            search_path = os.path.join(base_path, pattern)
        matches = glob_match(search_path, recursive=True)

        if not matches:
            return ToolResult(
                tool_call_id=call.id, name=call.name,
                success=True, output="(no matches)",
            )

        # Sort by mtime descending
        matches_with_mtime = []
        for f in matches:
            try:
                mtime = os.path.getmtime(f)
            except OSError:
                mtime = 0
            matches_with_mtime.append((f, mtime))
        matches_with_mtime.sort(key=lambda x: x[1], reverse=True)

        lines = [f[0] for f in matches_with_mtime[:500]]
        return ToolResult(
            tool_call_id=call.id, name=call.name,
            success=True, output="\n".join(lines),
        )
