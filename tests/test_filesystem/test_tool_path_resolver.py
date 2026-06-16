"""Filesystem access integration tests for file tools."""

from miniclaudecode.core.state import ToolCall
from miniclaudecode.filesystem.path_resolver import PathResolver
from miniclaudecode.tools.edit.apply_patch import ApplyPatchTool
from miniclaudecode.tools.edit.write_file import WriteFileTool
from miniclaudecode.tools.read.glob_match import GlobMatchTool
from miniclaudecode.tools.read.list_dir import ListDirTool
from miniclaudecode.tools.read.read_file import ReadFileTool
from miniclaudecode.tools.read.search_content import SearchContentTool


async def test_read_file_denies_external_path_without_whitelist(temp_dir):
    external = temp_dir.parent / "outside-read.txt"
    external.write_text("secret", encoding="utf-8")
    resolver = PathResolver(workspace_root=temp_dir)
    tool = ReadFileTool(path_resolver=resolver)

    result = await tool.execute(ToolCall(
        id="read-1",
        name="read_file",
        arguments={"file_path": str(external)},
    ))

    assert not result.success
    assert "Path access denied" in (result.error or "")


async def test_read_file_allows_whitelisted_external_path(temp_dir):
    external_dir = temp_dir.parent / "allowed"
    external_dir.mkdir(exist_ok=True)
    external = external_dir / "outside-read.txt"
    external.write_text("visible", encoding="utf-8")
    resolver = PathResolver(workspace_root=temp_dir, whitelist={external_dir})
    tool = ReadFileTool(path_resolver=resolver)

    result = await tool.execute(ToolCall(
        id="read-2",
        name="read_file",
        arguments={"file_path": str(external)},
    ))

    assert result.success
    assert "visible" in (result.output or "")


async def test_list_dir_denies_external_path_without_whitelist(temp_dir):
    external_dir = temp_dir.parent / "outside-list"
    external_dir.mkdir(exist_ok=True)
    (external_dir / "file.txt").write_text("data", encoding="utf-8")
    resolver = PathResolver(workspace_root=temp_dir)
    tool = ListDirTool(path_resolver=resolver)

    result = await tool.execute(ToolCall(
        id="list-1",
        name="list_dir",
        arguments={"path": str(external_dir)},
    ))

    assert not result.success
    assert "Path access denied" in (result.error or "")


async def test_list_dir_allows_whitelisted_external_path(temp_dir):
    external_dir = temp_dir.parent / "allowed-list"
    external_dir.mkdir(exist_ok=True)
    (external_dir / "file.txt").write_text("data", encoding="utf-8")
    resolver = PathResolver(workspace_root=temp_dir, whitelist={external_dir})
    tool = ListDirTool(path_resolver=resolver)

    result = await tool.execute(ToolCall(
        id="list-2",
        name="list_dir",
        arguments={"path": str(external_dir)},
    ))

    assert result.success
    assert "file.txt" in (result.output or "")


async def test_glob_match_denies_external_base_path_without_whitelist(temp_dir):
    external_dir = temp_dir.parent / "outside-glob"
    external_dir.mkdir(exist_ok=True)
    (external_dir / "file.py").write_text("print('x')", encoding="utf-8")
    resolver = PathResolver(workspace_root=temp_dir)
    tool = GlobMatchTool(path_resolver=resolver)

    result = await tool.execute(ToolCall(
        id="glob-1",
        name="glob_match",
        arguments={"path": str(external_dir), "pattern": "*.py"},
    ))

    assert not result.success
    assert "Path access denied" in (result.error or "")


async def test_glob_match_allows_whitelisted_external_base_path(temp_dir):
    external_dir = temp_dir.parent / "allowed-glob"
    external_dir.mkdir(exist_ok=True)
    external_file = external_dir / "file.py"
    external_file.write_text("print('x')", encoding="utf-8")
    resolver = PathResolver(workspace_root=temp_dir, whitelist={external_dir})
    tool = GlobMatchTool(path_resolver=resolver)

    result = await tool.execute(ToolCall(
        id="glob-2",
        name="glob_match",
        arguments={"path": str(external_dir), "pattern": "*.py"},
    ))

    assert result.success
    assert str(external_file) in (result.output or "")


async def test_search_content_denies_external_path_without_whitelist(temp_dir):
    external_dir = temp_dir.parent / "outside-search"
    external_dir.mkdir(exist_ok=True)
    (external_dir / "file.txt").write_text("needle", encoding="utf-8")
    resolver = PathResolver(workspace_root=temp_dir)
    tool = SearchContentTool(path_resolver=resolver)

    result = await tool.execute(ToolCall(
        id="search-1",
        name="search_content",
        arguments={"path": str(external_dir), "pattern": "needle"},
    ))

    assert not result.success
    assert "Path access denied" in (result.error or "")


async def test_write_file_denies_external_path_without_whitelist(temp_dir):
    external = temp_dir.parent / "outside-write.txt"
    resolver = PathResolver(workspace_root=temp_dir)
    tool = WriteFileTool(path_resolver=resolver)

    result = await tool.execute(ToolCall(
        id="write-1",
        name="write_file",
        arguments={"file_path": str(external), "content": "blocked"},
    ))

    assert not result.success
    assert "Path access denied" in (result.error or "")
    assert not external.exists()


async def test_apply_patch_denies_external_path_without_whitelist(temp_dir):
    external = temp_dir.parent / "outside-patch.txt"
    external.write_text("old\n", encoding="utf-8")
    resolver = PathResolver(workspace_root=temp_dir)
    tool = ApplyPatchTool(path_resolver=resolver)

    result = await tool.execute(ToolCall(
        id="patch-1",
        name="apply_patch",
        arguments={"file_path": str(external), "diff": ""},
    ))

    assert not result.success
    assert "Path access denied" in (result.error or "")
    assert external.read_text(encoding="utf-8") == "old\n"
