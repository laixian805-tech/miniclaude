"""E2E: 基本任务流程 — 事件总线、上下文管道、工具执行."""

import asyncio
from pathlib import Path

import pytest


class TestEventBusIntegration:
    """测试 EventBus 在整个流程中的集成."""

    async def test_event_flow_sequence(self, event_bus):
        """验证完整的事件流顺序."""
        from miniclaudecode.runtime.signals import Event, Signal

        events = []

        async def collector(e):
            events.append(e.signal.value)

        await event_bus.subscribe(Signal.SESSION_STARTED, collector)
        await event_bus.subscribe(Signal.STEP_STARTING, collector)
        await event_bus.subscribe(Signal.STEP_COMPLETED, collector)
        await event_bus.subscribe(Signal.SESSION_ENDED, collector)

        await event_bus.publish(Event(Signal.SESSION_STARTED, "test", {}, "s1"))
        await event_bus.publish(Event(Signal.STEP_STARTING, "test", {}, "s1"))
        await event_bus.publish(Event(Signal.STEP_COMPLETED, "test", {}, "s1"))
        await event_bus.publish(Event(Signal.SESSION_ENDED, "test", {}, "s1"))

        expected = ["session.started", "step.starting", "step.completed", "session.ended"]
        assert events == expected


class TestMemoryDBIntegration:
    """测试 MemoryDatabase CRUD 操作."""

    def test_session_crud(self, memory_db):
        """测试会话 CRUD."""
        sid = memory_db.insert_session(task="test")
        session = memory_db.get_session(sid)
        assert session["task"] == "test"

        memory_db.update_session(sid, stop_reason="task_done")
        session = memory_db.get_session(sid)
        assert session["stop_reason"] == "task_done"

    def test_memory_put_and_search(self, memory_db):
        """测试记忆存储和 FTS5 搜索."""
        memory_db.put_memory("key1", "Python async programming guide", scope="session")
        memory_db.put_memory("key2", "JavaScript callback patterns", scope="session")

        results = memory_db.search_memories("Python", limit=5)
        assert len(results) >= 1
        assert "Python" in results[0]["value"]

    def test_file_index_and_search(self, memory_db):
        """测试文件索引和 FTS5 文件搜索."""
        memory_db.index_file("test.py", "import asyncio\n\nasync def main():\n    pass",
                            content_hash="abc", mtime=1.0, size=50)
        memory_db.index_file("other.py", "def foo(): return 42",
                            content_hash="def", mtime=2.0, size=25)

        results = memory_db.search_files("asyncio", top_k=5)
        assert len(results) >= 1
        assert "test.py" in results[0]["file_path"]


class TestPathResolver:
    """测试 PathResolver."""

    def test_workspace_path_allowed(self, path_resolver, sample_file):
        """测试工作区内的路径允许访问."""
        result = path_resolver.resolve("test.py")
        assert result.access_granted
        assert result.is_workspace

    def test_external_path_denied(self, path_resolver, temp_dir):
        """测试工作区外的路径被拒绝."""
        external = temp_dir.parent / "outside.txt"
        external.write_text("data")
        result = path_resolver.resolve(str(external))
        assert not result.access_granted

    def test_git_dir_denied(self, path_resolver, temp_dir):
        """测试 .git 目录被拒绝."""
        git_dir = temp_dir / ".git"
        git_dir.mkdir(exist_ok=True)
        config_file = git_dir / "config"
        config_file.write_text("[core]")
        result = path_resolver.resolve(str(config_file))
        assert not result.access_granted


class TestTaskDatabase:
    """测试 Task 数据库."""

    def test_task_checkpoint_cycle(self, temp_db_path):
        """测试完整的任务检查点周期."""
        from miniclaudecode.db.migrations import MigrationRunner
        from miniclaudecode.tasks.manager import TaskManager

        migrations_dir = Path(__file__).parent.parent.parent / "src" / "miniclaudecode" / "tasks" / "migrations"
        runner = MigrationRunner(temp_db_path)
        runner.apply_pending(migrations_dir)
        runner.close()

        from pathlib import Path as P
        tm = TaskManager(temp_db_path)

        # Create
        tm.create("test task", session_id="s1", task_id="task-1")
        tm.start("task-1")

        # Save checkpoint
        from miniclaudecode.core.state import TaskState
        state = TaskState(session_id="s1", task="test task")
        tm.save_checkpoint("task-1", state)

        # Resume
        data = tm.resume("task-1")
        assert data is not None
        assert data["checkpoint"] is not None

        tm.close()
