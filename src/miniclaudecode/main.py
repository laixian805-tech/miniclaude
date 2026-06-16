"""CLI 入口 — Typer + Rich, AgentRuntime 组合根."""

import asyncio
import os
from pathlib import Path
from typing import Annotated, Optional

import typer
from rich.console import Console
from rich.panel import Panel

from .config import Config, LLMProvider
from .core.state import StopReason
from .llm.anthropic import AnthropicBackend
from .llm.openai import OpenAIBackend
from .llm.base import LLMBackend
from .tools.registry import ToolRegistry
from .tools.validator import EditValidator
from .tools.read.read_file import ReadFileTool
from .tools.read.list_dir import ListDirTool
from .tools.read.search_content import SearchContentTool
from .tools.read.glob_match import GlobMatchTool
from .tools.read.web_search import WebSearchTool
from .tools.edit.write_file import WriteFileTool
from .tools.edit.apply_patch import ApplyPatchTool
from .tools.shell.bash_exec import BashExecTool
from .tools.git.git_status import GitStatusTool
from .tools.git.git_diff import GitDiffTool
from .tools.git.git_commit import GitCommitTool
from .tools.git.git_branch import GitBranchTool
from .tools.meta.task import TaskTool
from .tools.meta.memory import MemoryTool
from .permissions.modes import PermissionMode
from .utils.logging import setup_logging, get_logger

app = typer.Typer(
    name="mcc",
    help="MiniClaudeCode — 轻量级 Coding Agent CLI",
    invoke_without_command=True,
)
console = Console()


def _create_llm_backend(config: Config) -> LLMBackend:
    """根据配置创建 LLM 后端."""
    if config.llm.provider == LLMProvider.ANTHROPIC:
        api_key = config.anthropic_api_key
        if not api_key:
            raise typer.BadParameter("ANTHROPIC_API_KEY not set.")
        return AnthropicBackend(
            api_key=api_key, model=config.llm.model,
            base_url=config.llm.base_url,
            max_tokens=config.llm.max_tokens,
            temperature=config.llm.temperature,
        )
    else:
        api_key = config.openai_api_key
        if not api_key:
            raise typer.BadParameter("OPENAI_API_KEY not set.")
        return OpenAIBackend(
            api_key=api_key, model=config.llm.model,
            base_url=config.llm.base_url,
            max_tokens=config.llm.max_tokens,
            temperature=config.llm.temperature,
        )


def _create_registry(validator: EditValidator | None = None) -> ToolRegistry:
    """创建工具注册中心并注册全部 14 个工具."""
    reg = ToolRegistry()
    reg.register(ReadFileTool(on_read=validator))
    reg.register(ListDirTool())
    reg.register(SearchContentTool())
    reg.register(GlobMatchTool())
    reg.register(WebSearchTool())
    reg.register(WriteFileTool())
    reg.register(ApplyPatchTool())
    reg.register(BashExecTool())
    reg.register(GitStatusTool())
    reg.register(GitDiffTool())
    reg.register(GitCommitTool())
    reg.register(GitBranchTool())
    reg.register(TaskTool())
    reg.register(MemoryTool())
    return reg


def _run_agent(
    task: str,
    model: str | None,
    provider: str | None,
    max_steps: int | None,
    permission_mode: str | None,
    project_dir: str | None = None,
    db_path: str | None = None,
    allow_paths: list[str] | None = None,
    task_id: str | None = None,
    resume: str | None = None,
    mcp_config: str | None = None,
) -> None:
    """执行 Agent 任务."""
    config = Config()
    if model:
        config.llm.model = model
    if provider:
        try:
            config.llm.provider = LLMProvider(provider)
        except ValueError:
            console.print(f"[red]Invalid provider: {provider}[/]")
            raise typer.Exit(1)
    if max_steps:
        config.max_steps = max_steps
    if permission_mode:
        try:
            config.permission_mode = PermissionMode(permission_mode)
        except ValueError:
            modes = [m.value for m in PermissionMode]
            console.print(f"[red]Invalid mode: {permission_mode}. Choose from: {modes}[/]")
            raise typer.Exit(1)

    # ── 新 CLI 参数 ──
    if db_path:
        config.db_path = Path(db_path)
    if allow_paths:
        config.allow_paths = [Path(p) for p in allow_paths]
    if task_id:
        config.task_id = task_id
    if resume:
        config.resume = True
        config.task_id = resume
    if mcp_config:
        config.mcp_config_path = Path(mcp_config)

    # ── 切换项目目录 ──
    if project_dir:
        config.project_dir = project_dir
    target = Path(config.project_dir).resolve()
    if not target.is_dir():
        console.print(f"[red]Project directory not found: {target}[/]")
        raise typer.Exit(1)
    os.chdir(str(target))
    console.print(f"[dim]Project: {target}[/]")

    setup_logging(config.log_level)

    console.print(Panel.fit(
        f"[bold]Project:[/] {Path.cwd()}\n"
        f"[bold]Model:[/] {config.llm.model} ({config.llm.provider.value})  |  "
        f"[bold]Mode:[/] {config.permission_mode.value}  |  "
        f"[bold]Max steps:[/] {config.max_steps}\n"
        f"[bold]Task:[/] {task}",
        title="[bold]MiniClaudeCode[/]",
    ))

    llm = _create_llm_backend(config)

    # ── 统一使用 AgentRuntime (组合根模式) ──
    from .runtime.runtime import AgentRuntime
    runtime = AgentRuntime(config, llm)

    if config.resume and config.task_id:
        state = asyncio.run(runtime.resume(config.task_id))
    else:
        state = asyncio.run(runtime.run(task, task_id=config.task_id or config.task_id))

    asyncio.run(runtime.shutdown())
    _print_result(state, config)


def _print_result(state, config: Config) -> None:
    """打印任务结果."""
    if state.stop_reason == StopReason.TASK_DONE:
        console.print("\n[green][OK] Task completed[/]")
    elif state.stop_reason == StopReason.MAX_STEPS:
        console.print(f"\n[yellow][MAX] Max steps ({config.max_steps}) reached[/]")
    elif state.stop_reason == StopReason.COST_LIMIT:
        console.print("\n[yellow][COST] Cost limit reached[/]")
    elif state.stop_reason == StopReason.USER_INTERRUPT:
        console.print("\n[yellow][STOP] Interrupted by user[/]")
    elif state.stop_reason == StopReason.ERROR:
        console.print("\n[red][ERR] Fatal error[/]")
    console.print(
        f"Steps: {state.current_step} | "
        f"Tools: {state.tool_invocations} | "
        f"Tokens: {state.token_usage.total:,}"
    )


@app.callback()
def main(
    ctx: typer.Context,
    task: Annotated[
        Optional[str],
        typer.Argument(help="Task description in natural language."),
    ] = None,
    model: Annotated[
        Optional[str], typer.Option("--model", "-m", help="Model to use.")
    ] = None,
    provider: Annotated[
        Optional[str], typer.Option("--provider", "-p", help="LLM provider: anthropic or openai.")
    ] = None,
    max_steps: Annotated[
        Optional[int], typer.Option("--max-steps", help="Maximum agent steps.")
    ] = None,
    permission_mode: Annotated[
        Optional[str], typer.Option("--mode", help="Permission mode: read-only, safe-edit, dev, dangerous.")
    ] = None,
    project_dir: Annotated[
        Optional[str], typer.Option("--project", "-C", help="Project root directory.")
    ] = None,
    # ── 新增 CLI flags ──
    db_path: Annotated[
        Optional[str], typer.Option("--db-path", help="SQLite database path.")
    ] = None,
    allow_path: Annotated[
        Optional[list[str]], typer.Option("--allow-path", help="External directory whitelist (repeatable).")
    ] = None,
    task_id: Annotated[
        Optional[str], typer.Option("--task-id", help="Task persistence ID.")
    ] = None,
    resume: Annotated[
        Optional[str], typer.Option("--resume", help="Resume from task checkpoint.")
    ] = None,
    mcp_config: Annotated[
        Optional[str], typer.Option("--mcp-config", help="MCP server config JSON file.")
    ] = None,
) -> None:
    """MiniClaudeCode — 轻量级 Coding Agent CLI."""
    if task is not None and task.strip() in ("version", "tools"):
        if task.strip() == "version":
            _version()
        elif task.strip() == "tools":
            _tools()
        return

    if ctx.invoked_subcommand is not None:
        return

    if task is None:
        console.print("[yellow]Please provide a task. Example:[/]")
        console.print('  mcc "读取 hello.py，告诉我它做了什么"')
        console.print("\n[dim]Or use: mcc --help[/]")
        raise typer.Exit(0)

    _run_agent(
        task, model, provider, max_steps, permission_mode, project_dir,
        db_path=db_path, allow_paths=allow_path, task_id=task_id,
        resume=resume, mcp_config=mcp_config,
    )


def _version() -> None:
    from . import __version__
    console.print(f"MiniClaudeCode v{__version__}")


def _tools() -> None:
    registry = _create_registry(validator=None)
    from rich.table import Table
    table = Table(title="Available Tools")
    table.add_column("Group", style="dim")
    table.add_column("Name")
    table.add_column("Side Effect")
    table.add_column("Activation")
    for d in registry.all_defs:
        table.add_row(
            d.group.value, d.name, d.side_effect.value,
            f"round {d.activation_round}+" if d.activation_round > 0 else "always",
        )
    console.print(table)


@app.command()
def version() -> None:
    """Show version."""
    _version()


@app.command()
def tools() -> None:
    """List all available tools."""
    _tools()


if __name__ == "__main__":
    app()
