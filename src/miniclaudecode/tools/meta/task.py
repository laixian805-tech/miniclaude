"""Subtask management tool."""

import uuid

from ..base import SideEffect, Tool, ToolDef, ToolGroup
from ...core.state import TaskState, ToolCall, ToolResult


class TaskTool(Tool):
    """子任务创建与管理."""

    def __init__(self) -> None:
        super().__init__(ToolDef(
            name="task",
            description="Create and manage sub-tasks for complex multi-step work.",
            parameters={
                "action": {
                    "type": "string",
                    "enum": ["create", "complete", "list"],
                    "description": "Action: create a new subtask, mark one complete, or list all.",
                },
                "title": {
                    "type": "string",
                    "description": "Task title (required for create).",
                },
                "task_id": {
                    "type": "string",
                    "description": "Task ID (required for complete).",
                },
            },
            required=["action"],
            group=ToolGroup.META,
            side_effect=SideEffect.PURE,
        ))

        self._tasks: dict[str, dict[str, object]] = {}

    async def execute(self, call: ToolCall) -> ToolResult:
        action = str(call.arguments.get("action", "list"))

        if action == "create":
            title = str(call.arguments.get("title", "Untitled"))
            tid = uuid.uuid4().hex[:8]
            self._tasks[tid] = {"id": tid, "title": title, "status": "pending"}
            return ToolResult(
                tool_call_id=call.id, name=call.name,
                success=True, output=f"Created task [{tid}]: {title}",
            )
        elif action == "complete":
            tid = str(call.arguments.get("task_id", ""))
            if tid in self._tasks:
                self._tasks[tid]["status"] = "completed"
                return ToolResult(
                    tool_call_id=call.id, name=call.name,
                    success=True, output=f"Completed task [{tid}]",
                )
            return ToolResult(
                tool_call_id=call.id, name=call.name,
                success=False, error=f"Task not found: {tid}",
            )
        else:
            # list
            if not self._tasks:
                return ToolResult(
                    tool_call_id=call.id, name=call.name,
                    success=True, output="(no tasks)",
                )
            lines = [
                f"[{t['id']}] [{t['status']}] {t['title']}"
                for t in self._tasks.values()
            ]
            return ToolResult(
                tool_call_id=call.id, name=call.name,
                success=True, output="\n".join(lines),
            )
