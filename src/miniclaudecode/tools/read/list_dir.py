"""List directory tool."""

import os
from typing import TYPE_CHECKING

from ...core.state import ToolCall, ToolResult
from ..base import SideEffect, Tool, ToolDef, ToolGroup

if TYPE_CHECKING:
    from ...filesystem.path_resolver import PathResolver


class ListDirTool(Tool):
    """列出目录内容."""

    def __init__(self, path_resolver: "PathResolver | None" = None) -> None:
        self._path_resolver = path_resolver
        super().__init__(ToolDef(
            name="list_dir",
            description="List files and directories in a given path.",
            parameters={
                "path": {
                    "type": "string",
                    "description": "Absolute path to the directory to list.",
                },
                "recursive": {
                    "type": "boolean",
                    "description": "Whether to list recursively (default: false).",
                },
                "depth": {
                    "type": "integer",
                    "description": "Max recursion depth (default: 2).",
                },
            },
            required=["path"],
            group=ToolGroup.READ,
            side_effect=SideEffect.PURE,
        ))

    async def execute(self, call: ToolCall) -> ToolResult:
        target = str(call.arguments.get("path", "."))
        recursive = bool(call.arguments.get("recursive", False))
        depth = int(call.arguments.get("depth", 2))

        if self._path_resolver:
            from ...filesystem.path_resolver import AccessType
            resolved = self._path_resolver.resolve(target, AccessType.READ)
            if not resolved.access_granted:
                return ToolResult(
                    tool_call_id=call.id,
                    name=call.name,
                    success=False,
                    error=f"Path access denied: {resolved.deny_reason}",
                )
            abs_path = str(resolved.absolute)
        else:
            abs_path = os.path.abspath(target)

        if not os.path.isdir(abs_path):
            return ToolResult(
                tool_call_id=call.id, name=call.name,
                success=False, error=f"Not a directory: {abs_path}",
            )

        try:
            lines = self._list(abs_path, recursive, depth)
        except PermissionError as exc:
            return ToolResult(
                tool_call_id=call.id, name=call.name,
                success=False, error=f"Permission denied: {exc}",
            )

        return ToolResult(
            tool_call_id=call.id, name=call.name,
            success=True, output="\n".join(lines),
        )

    def _list(self, root: str, recursive: bool, max_depth: int) -> list[str]:
        lines: list[str] = []
        if recursive:
            for dirpath, dirnames, filenames in os.walk(root):
                current_depth = dirpath[len(root):].count(os.sep)
                if current_depth >= max_depth:
                    dirnames.clear()
                rel = os.path.relpath(dirpath, root)
                prefix = f"{rel}/" if rel != "." else ""
                for name in sorted(dirnames):
                    lines.append(f"[dir]  {prefix}{name}/")
                for name in sorted(filenames):
                    lines.append(f"[file] {prefix}{name}")
        else:
            with os.scandir(root) as entries:
                for entry in sorted(entries, key=lambda e: e.name):
                    tag = "[dir] " if entry.is_dir() else "[file]"
                    lines.append(f"{tag} {entry.name}")
        return lines
