"""Shell execution tool."""

import asyncio
import os

from ..base import SideEffect, Tool, ToolDef, ToolGroup
from ...core.state import ToolCall, ToolResult
from ...permissions.sandbox import Sandbox, SandboxMode
from ...utils.logging import get_logger
from .danger_patterns import scan_command, DangerMatch

logger = get_logger()

# 最大输出字节数 (截断)
MAX_OUTPUT_BYTES = 100_000


class BashExecTool(Tool):
    """执行 Shell 命令 (经沙箱隔离)."""

    def __init__(self, sandbox: Sandbox | None = None) -> None:
        super().__init__(ToolDef(
            name="bash_exec",
            description="Execute a shell command. Returns stdout, stderr, and exit code. "
                        "Dangerous commands are blocked. Max output: 100KB.",
            parameters={
                "command": {
                    "type": "string",
                    "description": "The shell command to execute.",
                },
                "timeout": {
                    "type": "integer",
                    "description": "Timeout in milliseconds (max 600000, default 120000).",
                },
                "description": {
                    "type": "string",
                    "description": "Brief description of what this command does.",
                },
            },
            required=["command"],
            group=ToolGroup.SHELL,
            side_effect=SideEffect.EXTERNAL,
            activation_round=5,
            needs_confirm=True,
        ))
        self._sandbox = sandbox or Sandbox(mode=SandboxMode.PROCESS)

    async def execute(self, call: ToolCall) -> ToolResult:
        command = str(call.arguments.get("command", ""))
        timeout_ms = int(call.arguments.get("timeout", 120_000))

        if not command.strip():
            return ToolResult(
                tool_call_id=call.id, name=call.name,
                success=False, error="Empty command.",
            )

        # Danger check (pre-sandbox)
        dangers = scan_command(command)
        if dangers:
            criticals = [d for d in dangers if d.severity == "critical"]
            if criticals:
                return ToolResult(
                    tool_call_id=call.id, name=call.name,
                    success=False,
                    error=f"Dangerous command blocked: {criticals[0].description}",
                )

        # Execute via sandbox
        try:
            rc, stdout, stderr = await self._sandbox.run(
                command,
                cwd=os.getcwd(),
                timeout=timeout_ms / 1000.0,
            )
        except asyncio.TimeoutError:
            return ToolResult(
                tool_call_id=call.id, name=call.name,
                success=False,
                error=f"Command timed out after {timeout_ms}ms",
            )
        except Exception as exc:
            return ToolResult(
                tool_call_id=call.id, name=call.name,
                success=False,
                error=f"Sandbox execution failed: {exc}",
            )

        # Truncate
        truncated = False
        if len(stdout) > MAX_OUTPUT_BYTES:
            stdout = stdout[:MAX_OUTPUT_BYTES] + "\n... (output truncated)"
            truncated = True
        if len(stderr) > MAX_OUTPUT_BYTES:
            stderr = stderr[:MAX_OUTPUT_BYTES] + "\n... (output truncated)"
            truncated = True

        success = rc == 0
        output = stdout
        if stderr:
            output += f"\n[stderr]\n{stderr}"
        if truncated:
            output += "\n[warning: output was truncated]"

        return ToolResult(
            tool_call_id=call.id,
            name=call.name,
            success=success,
            output=output or f"(exit code: {rc})",
            error=None if success else f"Exit code: {rc}",
        )
