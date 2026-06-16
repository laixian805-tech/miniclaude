"""pytest fixtures — mock LLM, temp dirs, tool setup, database fixtures."""

import os
import tempfile
from pathlib import Path

import pytest


@pytest.fixture
def temp_dir():
    """临时工作目录."""
    with tempfile.TemporaryDirectory() as d:
        old_cwd = os.getcwd()
        os.chdir(d)
        try:
            yield Path(d)
        finally:
            os.chdir(old_cwd)


@pytest.fixture
def sample_file(temp_dir):
    """示例文件."""
    path = temp_dir / "test.py"
    path.write_text("def hello():\n    return 'world'\n")
    return path


@pytest.fixture
def mock_config():
    """Mock 配置."""
    from miniclaudecode.config import Config
    return Config(
        max_steps=10,
        cost_limit_usd=100,
        permission_mode="dev",
    )


@pytest.fixture
def temp_db_path():
    """临时 SQLite 数据库路径."""
    with tempfile.TemporaryDirectory() as d:
        db_path = Path(d) / "test.db"
        yield db_path


@pytest.fixture
def event_bus():
    """新建的 EventBus."""
    from miniclaudecode.runtime.event_bus import EventBus
    return EventBus()


@pytest.fixture
def path_resolver(temp_dir):
    """带临时工作区的 PathResolver."""
    from miniclaudecode.filesystem.path_resolver import PathResolver
    return PathResolver(workspace_root=temp_dir)


@pytest.fixture
def memory_db(temp_db_path):
    """已迁移的 MemoryDatabase."""
    from miniclaudecode.db.migrations import MigrationRunner
    from miniclaudecode.memory.database import MemoryDatabase

    migrations_dir = Path(__file__).parent.parent / "src" / "miniclaudecode" / "memory" / "migrations"
    runner = MigrationRunner(temp_db_path)
    runner.apply_pending(migrations_dir)
    runner.close()

    db = MemoryDatabase(temp_db_path)
    yield db
    db.close()
