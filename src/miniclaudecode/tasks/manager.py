"""TaskManager — 任务生命周期管理 (创建/检查点/恢复/取消)."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

from miniclaudecode.tasks.database import TaskDatabase
from miniclaudecode.utils.serialization import to_json_row

if TYPE_CHECKING:
    from miniclaudecode.core.state import TaskState, StepResult


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


class TaskManager:
    """任务管理器 — 使用独立 tasks.db 管理任务生命周期.

    功能:
    - 创建任务
    - 保存/加载检查点
    - 恢复执行
    - 取消任务
    - 步数快照
    """

    def __init__(self, db_path: Path) -> None:
        self._db = TaskDatabase(db_path)

    # ── Lifecycle ──

    def create(self, task: str, session_id: str, *,
               task_id: str | None = None,
               config: dict | None = None) -> dict:
        """创建新任务."""
        tid = task_id or uuid.uuid4().hex[:12]
        record = self._db.create_task(
            task_id=tid,
            session_id=session_id,
            task_description=task,
            status="pending",
            config=config or {},
        )
        return record

    def start(self, task_id: str) -> int:
        """标记任务为运行中."""
        return self._db.update_status(task_id, "running")

    def complete(self, task_id: str) -> int:
        """标记任务为完成."""
        return self._db.update_status(task_id, "completed", completed_at=_utcnow())

    def fail(self, task_id: str) -> int:
        """标记任务为失败."""
        return self._db.update_status(task_id, "failed", completed_at=_utcnow())

    def cancel(self, task_id: str) -> int:
        """取消任务."""
        self._db.update_status(task_id, "cancelled", completed_at=_utcnow())
        # 取消所有关联的后台任务
        bg_tasks = self._db.list_background_tasks(task_id)
        for bt in bg_tasks:
            if bt["status"] in ("pending", "running"):
                self._db.update_background_task(bt["id"], status="cancelled", completed=True)
        return 1

    # ── Checkpointing ──

    def save_checkpoint(self, task_id: str, state: "TaskState") -> int:
        """完整保存当前 TaskState 作为检查点."""
        state_json = state.model_dump_json()
        return self._db.save_checkpoint(task_id, state_json)

    def save_step(self, task_id: str, step_index: int, step: "StepResult") -> int:
        """保存单个步数快照."""
        step_json = step.model_dump_json()
        return self._db.save_step(task_id, step_index, step_json)

    def get_latest_checkpoint(self, task_id: str) -> dict | None:
        """获取最新检查点数据."""
        cp = self._db.get_latest_checkpoint(task_id)
        if cp:
            cp["checkpoint_data"] = json.loads(cp["checkpoint_data_json"])
        return cp

    def get_step_history(self, task_id: str) -> list[dict]:
        """获取任务的步数历史."""
        steps = self._db.get_steps(task_id)
        for s in steps:
            s["state"] = json.loads(s["state_json"])
        return steps

    # ── Resume ──

    def resume(self, task_id: str) -> dict | None:
        """加载恢复任务所需的完整状态.

        Returns:
            dict with keys: task_record, checkpoint_data, step_history, 或 None
        """
        task = self._db.get_task(task_id)
        if not task:
            return None

        cp = self.get_latest_checkpoint(task_id)
        steps = self.get_step_history(task_id)
        result = self._db.get_result(task_id)

        return {
            "task_record": task,
            "checkpoint": cp,
            "step_history": steps,
            "last_result": json.loads(result["result_json"]) if result else None,
        }

    # ── Query ──

    def get(self, task_id: str) -> dict | None:
        return self._db.get_task(task_id)

    def list_tasks(self, *, status: str | None = None,
                   limit: int = 20, offset: int = 0) -> list[dict]:
        return self._db.list_tasks(status=status, limit=limit, offset=offset)

    def delete(self, task_id: str) -> bool:
        return self._db.delete_task(task_id)

    def save_result(self, task_id: str, result: "TaskState") -> int:
        """保存最终任务结果."""
        return self._db.save_result(task_id, result.model_dump_json())

    # ── Background Tasks ──

    def register_background_task(self, bg_id: str, task_id: str, bg_type: str, *,
                                 bg_config: dict | None = None) -> int:
        return self._db.register_background_task(bg_id, task_id, bg_type, bg_config=bg_config)

    def update_background_progress(self, bg_id: str, progress: float, *,
                                   result: dict | None = None) -> int:
        return self._db.update_background_task(bg_id, progress=progress, result=result)

    def update_background_status(self, bg_id: str, status: str, *,
                                 result: dict | None = None) -> int:
        return self._db.update_background_task(
            bg_id, status=status, result=result,
            started=(status == "running"),
            completed=(status in ("completed", "failed", "cancelled")),
        )

    @property
    def database(self) -> TaskDatabase:
        return self._db

    def close(self) -> None:
        self._db.close()
