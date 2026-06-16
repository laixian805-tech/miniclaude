"""AgentRuntime — 顶层组合根, 拥有 EventBus, 连接所有子系统.

替代 main.py 中的手动装配 — 按依赖顺序初始化所有模块。
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any

from miniclaudecode.db.connection import ConnectionManager
from miniclaudecode.db.migrations import MigrationRunner
from miniclaudecode.filesystem.path_resolver import PathResolver
from miniclaudecode.filesystem.workspace import Workspace
from miniclaudecode.runtime.event_bus import EventBus
from miniclaudecode.runtime.heartbeat import HeartbeatService
from miniclaudecode.runtime.orchestrator import TaskOrchestrator
from miniclaudecode.runtime.signals import Signal

if TYPE_CHECKING:
    from miniclaudecode.config import Config
    from miniclaudecode.core.state import TaskState
    from miniclaudecode.llm.base import LLMBackend

logger = logging.getLogger(__name__)


class AgentRuntime:
    """顶层运行时 — 拥有并连接所有子系统.

    使用方式:
        runtime = AgentRuntime(config, llm_backend)
        await runtime.initialize()
        result = await runtime.run("your task here")
        await runtime.shutdown()
    """

    def __init__(self, config: Config, llm: LLMBackend) -> None:
        self._config = config
        self._llm = llm
        self._event_bus = EventBus()

        # 子模块 (在 initialize 中创建)
        self._workspace: Workspace | None = None
        self._path_resolver: PathResolver | None = None
        self._memory_db: Any = None
        self._task_db: Any = None
        self._task_manager: Any = None
        self._orchestrator: TaskOrchestrator | None = None
        self._heartbeat: HeartbeatService | None = None
        self._bg_worker: Any = None
        self._initialized = False

    async def initialize(self) -> None:
        """按依赖顺序初始化所有子系统.

        顺序:
          1. DB 连接 (memory + task)
          2. 迁移
          3. Workspace + PathResolver
          4. Memory store
          5. Task manager
          6. Tool registry (由调用方在 initialize 前准备好)
          7. Background worker
          8. Orchestrator
          9. Subscriptions (memory producers, audit, etc.)
        """
        # ── 1. DB 路径解析 ──
        memory_db_path = ConnectionManager.ensure_db_dir(
            ConnectionManager.get_memory_db_path(self._config)
        )
        tasks_db_path = ConnectionManager.ensure_db_dir(
            ConnectionManager.get_tasks_db_path(self._config)
        )

        # ── 2. 运行迁移 ──
        for db_path, migrations_dir in [
            (memory_db_path, Path(__file__).parent.parent / "memory" / "migrations"),
            (tasks_db_path, Path(__file__).parent.parent / "tasks" / "migrations"),
        ]:
            runner = MigrationRunner(db_path)
            applied = runner.apply_pending(migrations_dir)
            if applied:
                logger.info("已应用 %d 个迁移到 %s", len(applied), db_path)
            runner.close()

        # ── 3. Workspace + PathResolver ──
        self._workspace = Workspace(Path(self._config.project_dir))
        self._path_resolver = PathResolver(
            workspace_root=self._workspace.root,
            whitelist=set(self._config.allow_paths) if self._config.allow_paths else None,
        )
        logger.info("Workspace: %s", self._workspace.name)

        # ── 4. Memory store ──
        from miniclaudecode.memory.store import MemoryStore
        self._memory_store = MemoryStore(
            db_path=memory_db_path,
            session_id="default",
            event_bus=self._event_bus,
            memory_dir=self._config.memory_dir,
        )
        self._memory_db = self._memory_store.database

        # ── 5. Task manager ──
        from miniclaudecode.tasks.manager import TaskManager
        self._task_manager = TaskManager(tasks_db_path)

        # ── 6. Tool registry (register all 14 built-in tools) ──
        from miniclaudecode.tools.edit.apply_patch import ApplyPatchTool
        from miniclaudecode.tools.edit.write_file import WriteFileTool
        from miniclaudecode.tools.git.git_branch import GitBranchTool
        from miniclaudecode.tools.git.git_commit import GitCommitTool
        from miniclaudecode.tools.git.git_diff import GitDiffTool
        from miniclaudecode.tools.git.git_status import GitStatusTool
        from miniclaudecode.tools.meta.memory import MemoryTool
        from miniclaudecode.tools.meta.task import TaskTool
        from miniclaudecode.tools.read.glob_match import GlobMatchTool
        from miniclaudecode.tools.read.list_dir import ListDirTool
        from miniclaudecode.tools.read.read_file import ReadFileTool
        from miniclaudecode.tools.read.search_content import SearchContentTool
        from miniclaudecode.tools.read.web_search import WebSearchTool
        from miniclaudecode.tools.registry import ToolRegistry
        from miniclaudecode.tools.shell.bash_exec import BashExecTool
        from miniclaudecode.tools.validator import EditValidator

        self._validator = EditValidator(path_resolver=self._path_resolver)
        self._tool_registry = ToolRegistry(self._config)
        self._tool_registry.register(ReadFileTool(
            on_read=self._validator,
            path_resolver=self._path_resolver,
        ))
        self._tool_registry.register(ListDirTool(path_resolver=self._path_resolver))
        self._tool_registry.register(SearchContentTool(path_resolver=self._path_resolver))
        self._tool_registry.register(GlobMatchTool(path_resolver=self._path_resolver))
        self._tool_registry.register(WebSearchTool())
        self._tool_registry.register(WriteFileTool(path_resolver=self._path_resolver))
        self._tool_registry.register(ApplyPatchTool(path_resolver=self._path_resolver))
        self._tool_registry.register(BashExecTool())
        self._tool_registry.register(GitStatusTool())
        self._tool_registry.register(GitDiffTool())
        self._tool_registry.register(GitCommitTool())
        self._tool_registry.register(GitBranchTool())
        self._tool_registry.register(TaskTool())
        self._tool_registry.register(MemoryTool())
        logger.info("已注册 %d 个内置工具", len(self._tool_registry.all_names))

        # ── 7. Background worker ──
        from miniclaudecode.background.registry import create_default_registry
        from miniclaudecode.background.worker import BackgroundWorker
        self._bg_worker = BackgroundWorker(
            registry=create_default_registry(),
            event_bus=self._event_bus,
            task_db=self._task_manager.database if self._task_manager else None,
            max_concurrent=5,
        )

        # ── 8. 注册 memory producers 到 EventBus ──
        await self._subscribe_memory_producers()

        # 注册 audit logger
        from miniclaudecode.permissions.audit import AuditLogger
        self._audit_logger = AuditLogger(memory_db=self._memory_db)
        await self._subscribe_audit_logger()

        # ── 9. Orchestrator ──
        self._orchestrator = TaskOrchestrator(self._event_bus, self._task_manager)

        self._initialized = True
        logger.info("AgentRuntime 初始化完成")

    async def run(self, task: str, *,
                  task_id: str | None = None,
                  session_id: str | None = None) -> TaskState:
        """执行任务.

        Args:
            task: 任务描述
            task_id: 持久化任务 ID (用于后续恢复)
            session_id: 会话 ID

        Returns:
            TaskState 结果
        """
        if not self._initialized:
            await self.initialize()

        # 启动会话
        ctx = await self._orchestrator.start_session(
            task=task, session_id=session_id, task_id=task_id,
        )
        ctx.event_bus = self._event_bus
        ctx.config = self._config
        ctx.path_resolver = self._path_resolver
        ctx.memory_store = self._memory_store
        ctx.memory_db = self._memory_db
        ctx.task_manager = self._task_manager
        ctx.audit_logger = self._audit_logger

        # 创建 AgentLoop (注入 runtime 预构建的子系统)
        from miniclaudecode.core.loop import AgentLoop
        from miniclaudecode.permissions.policy import PermissionPolicy
        from miniclaudecode.tools.executor import ToolExecutor

        executor = ToolExecutor(
            self._tool_registry,
            event_bus=self._event_bus,
            bg_worker=self._bg_worker,
        )
        policy = PermissionPolicy(self._tool_registry)

        loop = AgentLoop(
            config=self._config,
            llm=self._llm,
            event_bus=self._event_bus,
            registry=self._tool_registry,
            executor=executor,
            validator=self._validator,
            policy=policy,
            workspace=self._workspace,
            path_resolver=self._path_resolver,
            memory_store=self._memory_store,
            task_manager=self._task_manager,
            orchestrator=self._orchestrator,
            bg_worker=self._bg_worker,
            audit_logger=self._audit_logger,
        )

        result = await loop.run(ctx)

        # 结束会话
        stop_reason = result.stop_reason.value if result.stop_reason else "unknown"
        await self._orchestrator.end_session(ctx.session_id, stop_reason)

        return result

    async def resume(self, task_id: str) -> TaskState:
        """从持久化检查点恢复执行."""
        if not self._initialized:
            await self.initialize()

        if not self._orchestrator:
            raise RuntimeError("Orchestrator not initialized")

        ctx = await self._orchestrator.resume_session(task_id)
        if ctx is None:
            raise RuntimeError(f"Failed to resume task: {task_id}")

        ctx.event_bus = self._event_bus
        ctx.config = self._config
        ctx.path_resolver = self._path_resolver
        ctx.memory_store = self._memory_store
        ctx.memory_db = self._memory_db
        ctx.task_manager = self._task_manager
        ctx.audit_logger = self._audit_logger

        from miniclaudecode.core.loop import AgentLoop
        from miniclaudecode.permissions.policy import PermissionPolicy
        from miniclaudecode.tools.executor import ToolExecutor

        executor = ToolExecutor(
            self._tool_registry,
            event_bus=self._event_bus,
            bg_worker=self._bg_worker,
        )
        policy = PermissionPolicy(self._tool_registry)

        loop = AgentLoop(
            config=self._config,
            llm=self._llm,
            event_bus=self._event_bus,
            registry=self._tool_registry,
            executor=executor,
            validator=self._validator,
            policy=policy,
            workspace=self._workspace,
            path_resolver=self._path_resolver,
            memory_store=self._memory_store,
            task_manager=self._task_manager,
            orchestrator=self._orchestrator,
            bg_worker=self._bg_worker,
            audit_logger=self._audit_logger,
        )

        result = await loop.run(ctx)
        stop_reason = result.stop_reason.value if result.stop_reason else "unknown"
        await self._orchestrator.end_session(ctx.session_id, stop_reason)
        return result

    async def shutdown(self) -> None:
        """优雅关闭: 取消后台任务, 关闭数据库连接."""
        if self._bg_worker:
            await self._bg_worker.shutdown()
        if self._memory_db:
            self._memory_db.close()
        if self._task_manager:
            self._task_manager.close()

    async def _subscribe_memory_producers(self) -> None:
        """订阅 memory producers 到事件总线."""
        if not self._memory_store:
            return
        from miniclaudecode.memory.producers import (
            ActionsProducer,
            ConstraintsProducer,
            ErrorsProducer,
            ModifiedFilesProducer,
            PatternsProducer,
        )

        producers = [
            ModifiedFilesProducer(self._memory_store),
            ActionsProducer(self._memory_store),
            ConstraintsProducer(self._memory_store),
            PatternsProducer(self._memory_store),
            ErrorsProducer(self._memory_store),
        ]

        signal_map = {
            "ModifiedFilesProducer": Signal.FILE_WRITTEN,
            "ActionsProducer": Signal.STEP_TOOL_DONE,
            "ConstraintsProducer": Signal.SESSION_STARTED,
            "PatternsProducer": Signal.STEP_PLANNED,
            "ErrorsProducer": Signal.TOOL_ERROR,
        }

        for p in producers:
            pname = type(p).__name__
            sig = signal_map.get(pname)
            if sig:
                await self._event_bus.subscribe(sig, p.on_event)

    async def _subscribe_audit_logger(self) -> None:
        """订阅审计日志到事件总线."""
        if not self._audit_logger:
            return
        await self._event_bus.subscribe(
            Signal.SESSION_STARTED,
            self._audit_logger.on_session_start,
        )
        await self._event_bus.subscribe(
            Signal.SESSION_ENDED,
            self._audit_logger.on_session_end,
        )
        await self._event_bus.subscribe(Signal.STEP_TOOL_DONE, self._audit_logger.on_tool_done)
        await self._event_bus.subscribe(
            Signal.TOOL_PERMISSION_DENY,
            self._audit_logger.on_permission_denied,
        )

    @property
    def event_bus(self) -> EventBus:
        return self._event_bus

    @property
    def workspace(self) -> Workspace | None:
        return self._workspace

    @property
    def path_resolver(self) -> PathResolver | None:
        return self._path_resolver
