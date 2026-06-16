"""Task 数据库 — 独立 SQLite 文件, 避免与 memory DB 的锁竞争."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from miniclaudecode.db.base import BaseRepository
from miniclaudecode.utils.serialization import from_json_row, to_json_row


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


class TaskDatabase(BaseRepository):
    """任务持久化数据库 (独立 tasks.db)."""

    # ═══════════════════════════════════════════════════════════
    # Tasks
    # ═══════════════════════════════════════════════════════════

    def create_task(self, task_id: str, session_id: str, task_description: str, *,
                    status: str = "pending", priority: int = 0,
                    config: dict | None = None) -> dict:
        now = _utcnow()
        self.insert(
            "INSERT INTO tasks (id, session_id, task_description, status, priority, "
            "config_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (task_id, session_id, task_description, status, priority,
             to_json_row(config or {}), now, now),
        )
        return self.get_task(task_id)

    def get_task(self, task_id: str) -> dict | None:
        row = self.fetchone("SELECT * FROM tasks WHERE id = ?", (task_id,))
        return dict(row) if row else None

    def update_status(self, task_id: str, status: str, *,
                      completed_at: str | None = None) -> int:
        now = _utcnow()
        if completed_at:
            return self.update(
                "UPDATE tasks SET status = ?, updated_at = ?, completed_at = ? WHERE id = ?",
                (status, now, completed_at, task_id),
            )
        return self.update(
            "UPDATE tasks SET status = ?, updated_at = ? WHERE id = ?",
            (status, now, task_id),
        )

    def list_tasks(self, *, status: str | None = None,
                   limit: int = 20, offset: int = 0) -> list[dict]:
        if status:
            rows = self.fetchall(
                "SELECT * FROM tasks WHERE status = ? ORDER BY updated_at DESC LIMIT ? OFFSET ?",
                (status, limit, offset),
            )
        else:
            rows = self.fetchall(
                "SELECT * FROM tasks ORDER BY updated_at DESC LIMIT ? OFFSET ?",
                (limit, offset),
            )
        return [dict(r) for r in rows]

    def delete_task(self, task_id: str) -> bool:
        return self.update("DELETE FROM tasks WHERE id = ?", (task_id,)) > 0

    # ═══════════════════════════════════════════════════════════
    # Steps
    # ═══════════════════════════════════════════════════════════

    def save_step(self, task_id: str, step_index: int, state_json: str) -> int:
        return self.insert(
            "INSERT INTO task_steps (task_id, step_index, state_json, created_at) "
            "VALUES (?, ?, ?, ?)",
            (task_id, step_index, state_json, _utcnow()),
        )

    def get_steps(self, task_id: str) -> list[dict]:
        rows = self.fetchall(
            "SELECT * FROM task_steps WHERE task_id = ? ORDER BY step_index",
            (task_id,),
        )
        return [dict(r) for r in rows]

    # ═══════════════════════════════════════════════════════════
    # Checkpoints
    # ═══════════════════════════════════════════════════════════

    def save_checkpoint(self, task_id: str, checkpoint_data_json: str) -> int:
        return self.insert(
            "INSERT INTO task_checkpoints (task_id, checkpoint_data_json, created_at) "
            "VALUES (?, ?, ?)",
            (task_id, checkpoint_data_json, _utcnow()),
        )

    def get_latest_checkpoint(self, task_id: str) -> dict | None:
        row = self.fetchone(
            "SELECT * FROM task_checkpoints WHERE task_id = ? ORDER BY id DESC LIMIT 1",
            (task_id,),
        )
        return dict(row) if row else None

    def list_checkpoints(self, task_id: str) -> list[dict]:
        rows = self.fetchall(
            "SELECT * FROM task_checkpoints WHERE task_id = ? ORDER BY id",
            (task_id,),
        )
        return [dict(r) for r in rows]

    # ═══════════════════════════════════════════════════════════
    # Results
    # ═══════════════════════════════════════════════════════════

    def save_result(self, task_id: str, result_json: str) -> int:
        return self.insert(
            "INSERT INTO task_results (task_id, result_json, created_at) VALUES (?, ?, ?)",
            (task_id, result_json, _utcnow()),
        )

    def get_result(self, task_id: str) -> dict | None:
        row = self.fetchone(
            "SELECT * FROM task_results WHERE task_id = ? ORDER BY id DESC LIMIT 1",
            (task_id,),
        )
        return dict(row) if row else None

    # ═══════════════════════════════════════════════════════════
    # Background Tasks
    # ═══════════════════════════════════════════════════════════

    def register_background_task(self, bg_id: str, task_id: str, bg_type: str, *,
                                 bg_config: dict | None = None) -> int:
        return self.insert(
            "INSERT INTO background_tasks (id, task_id, bg_type, bg_config_json, "
            "status, progress, created_at) VALUES (?, ?, ?, ?, 'pending', 0.0, ?)",
            (bg_id, task_id, bg_type, to_json_row(bg_config or {}), _utcnow()),
        )

    def update_background_task(self, bg_id: str, *,
                               status: str | None = None,
                               progress: float | None = None,
                               result: dict | None = None,
                               started: bool = False,
                               completed: bool = False) -> int:
        now = _utcnow()
        sets: list[str] = []
        params: list = []
        if status is not None:
            sets.append("status = ?")
            params.append(status)
        if progress is not None:
            sets.append("progress = ?")
            params.append(progress)
        if result is not None:
            sets.append("result_json = ?")
            params.append(to_json_row(result))
        if started:
            sets.append("started_at = ?")
            params.append(now)
        if completed:
            sets.append("completed_at = ?")
            params.append(now)
        if not sets:
            return 0
        params.append(bg_id)
        return self.update(
            f"UPDATE background_tasks SET {', '.join(sets)} WHERE id = ?",
            tuple(params),
        )

    def get_background_task(self, bg_id: str) -> dict | None:
        row = self.fetchone("SELECT * FROM background_tasks WHERE id = ?", (bg_id,))
        return dict(row) if row else None

    def list_background_tasks(self, task_id: str) -> list[dict]:
        rows = self.fetchall(
            "SELECT * FROM background_tasks WHERE task_id = ? ORDER BY id",
            (task_id,),
        )
        return [dict(r) for r in rows]
