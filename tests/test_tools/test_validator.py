"""Test read-before-edit validator."""

import pytest
from miniclaudecode.tools.validator import EditValidator
from miniclaudecode.core.state import ToolCall, TaskState


class TestEditValidator:
    def test_rejects_unread_file(self, sample_file):
        validator = EditValidator()
        state = TaskState(task="test")

        call = ToolCall(id="1", name="write_file", arguments={
            "file_path": str(sample_file),
            "content": "new content",
        })

        result = asyncio_run(validator.validate(call, state))
        assert result.arguments.get("__validation_error__") is not None
        assert "not read" in result.arguments["__validation_error__"].lower()

    def test_allows_read_file(self, sample_file):
        validator = EditValidator()
        state = TaskState(task="test")

        # Simulate a prior read
        validator.record_read(str(sample_file))

        call = ToolCall(id="1", name="write_file", arguments={
            "file_path": str(sample_file),
            "content": "new content",
        })

        result = asyncio_run(validator.validate(call, state))
        assert "__validation_error__" not in result.arguments

    def test_passes_non_edit_tools(self):
        validator = EditValidator()
        state = TaskState(task="test")

        call = ToolCall(id="1", name="read_file", arguments={
            "file_path": "/nonexistent",
        })

        result = asyncio_run(validator.validate(call, state))
        assert result == call  # Should pass through unchanged


def asyncio_run(coro):
    import asyncio
    return asyncio.run(coro)
