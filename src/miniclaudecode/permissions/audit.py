"""操作审计日志 — SQLite 存储 (同时保留 JSONL 导出能力)."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from miniclaudecode.core.state import ToolCall, ToolResult
from miniclaudecode.utils.logging import get_logger

if TYPE_CHECKING:
    from miniclaudecode.memory.database import MemoryDatabase

logger = get_logger()


class AuditLogger:
    """审计日志 — SQLite + 可选 JSONL 导出."""

    def __init__(self, *,
                 memory_db: "MemoryDatabase | None" = None,
                 log_dir: str | Path = "memory") -> None:
        self._db = memory_db
        # 保留 JSONL 路径用于向后兼容导出
        self._jsonl_path: Path | None = None
        if not memory_db:
            jsonl_dir = Path(log_dir)
            jsonl_dir.mkdir(parents=True, exist_ok=True)
            self._jsonl_path = jsonl_dir / "audit.jsonl"

    def log_execution(self, session_id: str, call: ToolCall,
                      result: ToolResult, step_index: int) -> None:
        """记录工具执行."""
        if self._db:
            self._db.log_audit_event(
                session_id=session_id,
                event_type="execution",
                tool_name=call.name,
                arguments=call.arguments,
                success=result.success,
                error=result.error,
                latency_ms=result.latency_ms,
            )
        elif self._jsonl_path:
            entry = {
                "timestamp": time.time(),
                "session_id": session_id,
                "step": step_index,
                "tool": call.name,
                "arguments": {k: v for k, v in call.arguments.items() if k not in ("content", "diff")},
                "success": result.success,
                "latency_ms": result.latency_ms,
            }
            with open(self._jsonl_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def log_permission_denied(self, session_id: str, call: ToolCall, reason: str) -> None:
        """记录权限拒绝."""
        if self._db:
            self._db.log_audit_event(
                session_id=session_id,
                event_type="permission_denied",
                tool_name=call.name,
                error=reason,
                success=False,
            )
        elif self._jsonl_path:
            entry = {
                "timestamp": time.time(),
                "session_id": session_id,
                "event": "permission_denied",
                "tool": call.name,
                "reason": reason,
            }
            with open(self._jsonl_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def log_session_start(self, session_id: str, task: str) -> None:
        if self._db:
            self._db.log_audit_event(session_id=session_id, event_type="session_start")
        elif self._jsonl_path:
            entry = {"timestamp": time.time(), "session_id": session_id, "event": "session_start", "task": task}
            with open(self._jsonl_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def log_session_end(self, session_id: str, stop_reason: str) -> None:
        if self._db:
            self._db.log_audit_event(session_id=session_id, event_type="session_end")
        elif self._jsonl_path:
            entry = {"timestamp": time.time(), "session_id": session_id, "event": "session_end", "stop_reason": stop_reason}
            with open(self._jsonl_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    # ── EventBus handlers ──

    async def on_session_start(self, event: "Event") -> None:
        self.log_session_start(event.session_id, event.payload.get("task", ""))

    async def on_session_end(self, event: "Event") -> None:
        self.log_session_end(event.session_id, event.payload.get("stop_reason", "unknown"))

    async def on_tool_done(self, event: "Event") -> None:
        # STEP_TOOL_DONE 事件的 payload
        pass  # 工具执行日志在 loop.py 中直接调用 log_execution

    async def on_permission_denied(self, event: "Event") -> None:
        self.log_permission_denied(
            event.session_id,
            ToolCall(id="", name=event.payload.get("tool_name", "unknown"), arguments={}),
            event.payload.get("reason", ""),
        )

    def export_jsonl(self, path: Path) -> int:
        """导出 SQLite 审计日志到 JSONL 文件 (向后兼容)."""
        if not self._db:
            return 0
        events = self._db.get_audit_events("", limit=10000)
        count = 0
        with open(path, "w", encoding="utf-8") as f:
            for evt in events:
                f.write(json.dumps(evt, ensure_ascii=False, default=str) + "\n")
                count += 1
        return count
