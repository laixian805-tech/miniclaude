"""Search content tool (ripgrep subprocess with fallback)."""

import subprocess
from typing import TYPE_CHECKING

from ...core.state import ToolCall, ToolResult
from ..base import SideEffect, Tool, ToolDef, ToolGroup

if TYPE_CHECKING:
    from ...filesystem.path_resolver import PathResolver


class SearchContentTool(Tool):
    """搜索文件内容 (优先 ripgrep)."""

    def __init__(self, path_resolver: "PathResolver | None" = None) -> None:
        self._path_resolver = path_resolver
        super().__init__(ToolDef(
            name="search_content",
            description="Search for a regex pattern in files. Uses ripgrep when available.",
            parameters={
                "pattern": {
                    "type": "string",
                    "description": "Regular expression pattern to search for.",
                },
                "path": {
                    "type": "string",
                    "description": "Directory or file to search in (default: current directory).",
                },
                "glob": {
                    "type": "string",
                    "description": "Glob pattern to filter files (e.g. '*.py').",
                },
                "output_mode": {
                    "type": "string",
                    "enum": ["content", "files_with_matches", "count"],
                    "description": "Output mode (default: files_with_matches).",
                },
            },
            required=["pattern"],
            group=ToolGroup.READ,
            side_effect=SideEffect.PURE,
        ))

    async def execute(self, call: ToolCall) -> ToolResult:
        pattern = str(call.arguments["pattern"])
        path = str(call.arguments.get("path", "."))
        glob_filter = call.arguments.get("glob")
        output_mode = str(call.arguments.get("output_mode", "files_with_matches"))

        if self._path_resolver:
            from ...filesystem.path_resolver import AccessType
            resolved = self._path_resolver.resolve(path, AccessType.READ)
            if not resolved.access_granted:
                return ToolResult(
                    tool_call_id=call.id,
                    name=call.name,
                    success=False,
                    error=f"Path access denied: {resolved.deny_reason}",
                )
            path = str(resolved.absolute)

        cmd = self._build_cmd(pattern, path, glob_filter, output_mode)
        try:
            proc = await _run_subprocess(cmd)
            if proc.returncode == 1:
                # rg returns 1 when no matches found
                return ToolResult(
                    tool_call_id=call.id, name=call.name,
                    success=True, output="(no matches)",
                )
            if proc.returncode != 0:
                return ToolResult(
                    tool_call_id=call.id, name=call.name,
                    success=False, error=f"Search failed: {proc.stderr}",
                )
            return ToolResult(
                tool_call_id=call.id, name=call.name,
                success=True, output=proc.stdout[:50000],
            )
        except FileNotFoundError:
            return ToolResult(
                tool_call_id=call.id, name=call.name,
                success=False, error="ripgrep (rg) not found. Install ripgrep.",
            )

    def _build_cmd(
        self,
        pattern: str,
        path: str,
        glob_filter: object,
        output_mode: str,
    ) -> list[str]:
        cmd = ["rg", "--no-heading", "--with-filename", "--line-number", "--color=never"]
        if output_mode == "files_with_matches":
            cmd.append("-l")
        elif output_mode == "count":
            cmd.append("-c")
        if glob_filter:
            cmd.extend(["--glob", str(glob_filter)])
        cmd.append(pattern)
        cmd.append(path)
        return cmd


async def _run_subprocess(
    cmd: list[str],
    timeout: float = 30.0,
) -> "subprocess.CompletedProcess[str]":
    import asyncio

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except TimeoutError:
        proc.kill()
        raise
    return subprocess.CompletedProcess(
        cmd,
        proc.returncode or 0,
        stdout.decode("utf-8", errors="replace") if stdout else "",
        stderr.decode("utf-8", errors="replace") if stderr else "",
    )
