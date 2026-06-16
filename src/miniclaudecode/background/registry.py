"""后台任务类型注册 — 类型名 → 处理器映射."""

from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable

from miniclaudecode.background.types import BackgroundTask

logger = logging.getLogger(__name__)

# 处理器签名: async (task, emit_progress) -> Any
BgHandler = Callable[[BackgroundTask, Callable[[float, str], Awaitable[None]]], Awaitable[Any]]


class BackgroundTaskRegistry:
    """注册后台任务类型及其处理器."""

    def __init__(self) -> None:
        self._handlers: dict[str, BgHandler] = {}

    def register(self, type_name: str, handler: BgHandler) -> None:
        """注册一个任务类型处理器."""
        self._handlers[type_name] = handler
        logger.debug("注册后台任务类型: %s", type_name)

    def get_handler(self, type_name: str) -> BgHandler | None:
        """获取任务类型处理器."""
        return self._handlers.get(type_name)

    def list_types(self) -> list[str]:
        """列出所有已注册的类型."""
        return sorted(self._handlers.keys())


# ── 预注册的内置处理器 ──

async def _shell_handler(task: BackgroundTask, emit_progress) -> Any:
    """执行 Shell 命令 (子进程)."""
    import asyncio

    cmd = task.config.get("command", task.config.get("cmd", ""))
    if not cmd:
        raise ValueError("Shell task requires 'command' in config")

    await emit_progress(0.1, f"Starting: {cmd[:80]}")

    proc = await asyncio.create_subprocess_shell(
        cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )

    await emit_progress(0.3, "Running...")

    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=task.config.get("timeout", 300))
    except asyncio.TimeoutError:
        proc.kill()
        raise TimeoutError(f"Command timed out: {cmd[:80]}")

    await emit_progress(0.8, "Processing output...")

    output = stdout.decode("utf-8", errors="replace")
    if proc.returncode != 0:
        error_msg = stderr.decode("utf-8", errors="replace") or f"Exit code: {proc.returncode}"
        raise RuntimeError(error_msg)

    await emit_progress(1.0, "Done")
    return {"output": output, "exit_code": proc.returncode}


async def _web_search_handler(task: BackgroundTask, emit_progress) -> Any:
    """Web 搜索 (由 web_search 工具调用)."""
    await emit_progress(0.2, "Searching...")
    # 实际搜索逻辑由 web_search 工具处理
    # 这里只是后台任务框架的占位符
    await emit_progress(1.0, "Done")
    return {"results": []}


async def _file_scan_handler(task: BackgroundTask, emit_progress) -> Any:
    """文件扫描 (预取文件树)."""
    from pathlib import Path

    root = Path(task.config.get("root", "."))
    max_files = task.config.get("max_files", 500)

    await emit_progress(0.1, f"Scanning: {root}")

    files: list[str] = []
    skip_dirs = {".git", "node_modules", "__pycache__", ".venv", "venv", ".mcc"}
    try:
        for entry in root.rglob("*"):
            if len(files) >= max_files:
                break
            if any(skip in entry.parts for skip in skip_dirs):
                continue
            if entry.is_file():
                files.append(str(entry.relative_to(root)))
    except OSError:
        pass

    await emit_progress(1.0, f"Found {len(files)} files")
    return {"files": files, "root": str(root)}


def create_default_registry() -> BackgroundTaskRegistry:
    """创建预填充的注册表."""
    reg = BackgroundTaskRegistry()
    reg.register("shell", _shell_handler)
    reg.register("web_search", _web_search_handler)
    reg.register("file_scan", _file_scan_handler)
    reg.register("git_operation", _shell_handler)  # git 操作也走 shell
    return reg
