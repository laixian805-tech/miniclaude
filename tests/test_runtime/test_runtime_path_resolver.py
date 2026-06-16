"""Runtime integration tests for filesystem access wiring."""

from collections.abc import AsyncIterator
from pathlib import Path

from miniclaudecode.config import Config
from miniclaudecode.llm.base import LLMBackend, LLMResponse, ToolDef
from miniclaudecode.runtime.runtime import AgentRuntime


class DummyLLM(LLMBackend):
    """LLM stub used only to initialize runtime dependencies."""

    async def chat(
        self,
        messages: list[dict[str, object]],
        tools: list[ToolDef],
        system_prompt: str,
    ) -> LLMResponse:
        return LLMResponse(text="ok")

    async def chat_stream(
        self,
        messages: list[dict[str, object]],
        tools: list[ToolDef],
        system_prompt: str,
    ) -> AsyncIterator[tuple[str, LLMResponse | None]]:
        yield "", LLMResponse(text="ok")


async def test_runtime_injects_path_resolver_into_filesystem_tools(temp_dir):
    external_dir = temp_dir.parent / "runtime-allowed"
    external_dir.mkdir(exist_ok=True)
    config = Config(
        project_dir=str(temp_dir),
        db_path=temp_dir / ".mcc-test" / "memory.db",
        memory_dir=temp_dir / ".mcc-test" / "memory",
        allow_paths=[external_dir],
    )
    runtime = AgentRuntime(config, DummyLLM())

    await runtime.initialize()
    try:
        registry = runtime._tool_registry
        resolver = runtime.path_resolver

        assert resolver is not None
        assert Path(external_dir).resolve() in resolver.whitelist
        for name in (
            "read_file",
            "list_dir",
            "glob_match",
            "search_content",
            "write_file",
            "apply_patch",
        ):
            tool = registry.get(name)
            assert tool is not None
            assert tool._path_resolver is resolver
    finally:
        await runtime.shutdown()
