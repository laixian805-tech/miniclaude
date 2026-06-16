"""Memory query/write tool."""

from ..base import SideEffect, Tool, ToolDef, ToolGroup
from ...core.state import ToolCall, ToolResult


class MemoryTool(Tool):
    """会话记忆查询与写入."""

    def __init__(self, memory_store: object = None) -> None:
        self._store = memory_store
        super().__init__(ToolDef(
            name="memory",
            description="Query or write to session/project memory.",
            parameters={
                "action": {
                    "type": "string",
                    "enum": ["read", "write", "list_keys"],
                    "description": "Action: read a key, write key=value, or list all keys.",
                },
                "key": {
                    "type": "string",
                    "description": "Memory key (for read/write).",
                },
                "value": {
                    "type": "string",
                    "description": "Value to store (for write).",
                },
                "scope": {
                    "type": "string",
                    "enum": ["session", "project"],
                    "description": "Memory scope: session (current run) or project (persistent).",
                },
            },
            required=["action"],
            group=ToolGroup.META,
            side_effect=SideEffect.MUTATING,
        ))

    async def execute(self, call: ToolCall) -> ToolResult:
        action = str(call.arguments.get("action", "list_keys"))
        scope = str(call.arguments.get("scope", "session"))
        key = call.arguments.get("key")

        # This tool delegates to the MemoryStore (injected at construction)
        # Phase 1: return placeholder; Phase 3: full integration
        store = self._store
        if store is None:
            return ToolResult(
                tool_call_id=call.id, name=call.name,
                success=True,
                output=f"Memory store not attached. Action '{action}' on scope '{scope}' would be performed.",
            )

        # Delegate to store methods (to be implemented in Phase 3)
        return ToolResult(
            tool_call_id=call.id, name=call.name,
            success=True,
            output=f"Memory action '{action}' complete.",
        )
