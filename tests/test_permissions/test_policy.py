"""Test permission policy decisions."""

import pytest
from miniclaudecode.permissions.policy import PermissionPolicy, Decision
from miniclaudecode.permissions.modes import PermissionMode
from miniclaudecode.config import Config
from miniclaudecode.core.state import TaskState, ToolCall


class TestPermissionPolicy:
    @pytest.fixture
    def policy(self):
        return PermissionPolicy()

    @pytest.fixture
    def state(self):
        return TaskState(task="test")

    def test_read_only_denies_edit(self, policy, state):
        config = Config(permission_mode=PermissionMode.READ_ONLY)
        calls = [ToolCall(id="1", name="write_file", arguments={
            "file_path": "test.py", "content": "x"
        })]
        permitted, denied, needs_confirm = policy.filter_calls(calls, config, state)
        assert len(permitted) == 0
        assert len(denied) == 1
        assert len(needs_confirm) == 0

    def test_read_only_allows_read(self, policy, state):
        config = Config(permission_mode=PermissionMode.READ_ONLY)
        calls = [ToolCall(id="1", name="read_file", arguments={
            "file_path": "test.py"
        })]
        permitted, denied, needs_confirm = policy.filter_calls(calls, config, state)
        assert len(permitted) == 1
        assert len(denied) == 0
        assert len(needs_confirm) == 0

    def test_dev_allows_all(self, policy, state):
        config = Config(permission_mode=PermissionMode.DEV)
        calls = [
            ToolCall(id="1", name="read_file", arguments={"file_path": "test.py"}),
            ToolCall(id="2", name="write_file", arguments={"file_path": "test.py", "content": "x"}),
        ]
        permitted, denied, needs_confirm = policy.filter_calls(calls, config, state)
        assert len(permitted) == 2
        assert len(denied) == 0

    def test_blocks_dangerous_shell_command(self, policy, state):
        config = Config(permission_mode=PermissionMode.DEV)
        calls = [ToolCall(id="1", name="bash_exec", arguments={
            "command": "rm -rf /"
        })]
        permitted, denied, needs_confirm = policy.filter_calls(calls, config, state)
        assert len(permitted) == 0
        assert len(denied) == 1
        assert len(needs_confirm) == 0
