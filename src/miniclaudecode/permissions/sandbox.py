"""Shell 沙箱 — 可选 Docker/进程隔离."""

import os
import subprocess
from enum import Enum

from ..utils.logging import get_logger

logger = get_logger()


class SandboxMode(str, Enum):
    NONE = "none"        # 直接执行
    PROCESS = "process"  # 子进程隔离 (默认)
    DOCKER = "docker"    # Docker 容器隔离


class Sandbox:
    """命令执行沙箱."""

    def __init__(self, mode: SandboxMode = SandboxMode.PROCESS) -> None:
        self._mode = mode

    async def run(self, command: str, cwd: str | None = None, timeout: float = 120.0) -> tuple[int, str, str]:
        """在沙箱中执行命令."""
        if self._mode == SandboxMode.NONE:
            return await self._run_direct(command, cwd, timeout)
        elif self._mode == SandboxMode.PROCESS:
            return await self._run_process(command, cwd, timeout)
        else:
            return await self._run_docker(command, cwd, timeout)

    async def _run_direct(self, command: str, cwd: str | None, timeout: float) -> tuple[int, str, str]:
        import asyncio
        import os as _os
        proc = await asyncio.create_subprocess_shell(
            command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=cwd or _os.getcwd(),
        )
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        return (
            proc.returncode or 0,
            stdout.decode("utf-8", errors="replace") if stdout else "",
            stderr.decode("utf-8", errors="replace") if stderr else "",
        )

    async def _run_process(self, command: str, cwd: str | None, timeout: float) -> tuple[int, str, str]:
        # 子进程隔离: 限制环境变量、工作目录
        import asyncio
        clean_env = {
            "PATH": os.environ.get("PATH", "/usr/bin"),
            "HOME": os.environ.get("HOME", ""),
            "USER": os.environ.get("USER", ""),
        }
        proc = await asyncio.create_subprocess_shell(
            command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=cwd or os.getcwd(),
            env=clean_env,
        )
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        return (
            proc.returncode or 0,
            stdout.decode("utf-8", errors="replace") if stdout else "",
            stderr.decode("utf-8", errors="replace") if stderr else "",
        )

    async def _run_docker(self, command: str, cwd: str | None, timeout: float) -> tuple[int, str, str]:
        # Docker 隔离 (简化: 使用 alpine 容器)
        docker_cmd = (
            f'docker run --rm -v "$(pwd):/workspace" -w /workspace '
            f'alpine:latest sh -c "{command}"'
        )
        logger.warning(f"Docker sandbox executing: {command[:80]}...")
        return await self._run_direct(docker_cmd, cwd, timeout)
