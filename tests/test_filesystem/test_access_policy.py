"""AccessPolicy tests."""

from miniclaudecode.core.state import ToolCall
from miniclaudecode.filesystem.access_policy import AccessDecision, AccessPolicy
from miniclaudecode.filesystem.path_resolver import PathResolver
from miniclaudecode.permissions.modes import PermissionMode
from miniclaudecode.tools.edit.write_file import WriteFileTool
from miniclaudecode.tools.registry import ToolRegistry


def test_access_policy_uses_registry_side_effect(temp_dir):
    registry = ToolRegistry()
    registry.register(WriteFileTool())
    resolver = PathResolver(workspace_root=temp_dir)
    policy = AccessPolicy(
        resolver,
        mode=PermissionMode.READ_ONLY,
        registry=registry,
    )

    result = policy.check_tool(ToolCall(
        id="write-1",
        name="write_file",
        arguments={"file_path": str(temp_dir / "x.txt"), "content": "x"},
    ))

    assert result.decision == AccessDecision.DENY
    assert "read-only" in result.reason


def test_access_policy_denies_unapproved_external_path(temp_dir):
    registry = ToolRegistry()
    registry.register(WriteFileTool())
    resolver = PathResolver(workspace_root=temp_dir)
    policy = AccessPolicy(
        resolver,
        mode=PermissionMode.DEV,
        registry=registry,
    )

    result = policy.check_tool(ToolCall(
        id="write-2",
        name="write_file",
        arguments={"file_path": str(temp_dir.parent / "x.txt"), "content": "x"},
    ))

    assert result.decision == AccessDecision.DENY
    assert "路径访问被拒绝" in result.reason
