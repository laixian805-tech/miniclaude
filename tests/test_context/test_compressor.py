"""Test context compression."""

import pytest
from miniclaudecode.context.compressor import ContextCompressor, CompressLevel
from miniclaudecode.context.window import ConversationWindow, ConversationTurn


class TestContextCompressor:
    @pytest.fixture
    def compressor(self):
        return ContextCompressor(budget_tokens=1000)

    def test_no_compress_when_under_budget(self, compressor):
        window = ConversationWindow(max_tokens=1000)
        turn = ConversationTurn(role="user", content="hello", token_count=50)
        window.add_turn(turn)
        assert compressor.should_compress(window) == CompressLevel.NONE

    def test_stale_snip_at_50_percent(self, compressor):
        compressor = ContextCompressor(budget_tokens=100)
        window = ConversationWindow(max_tokens=100)
        turn = ConversationTurn(role="user", content="x" * 200, token_count=60)
        window.add_turn(turn)
        assert compressor.should_compress(window) == CompressLevel.STALE_SNIP

    def test_hard_truncate_at_95_percent(self, compressor):
        compressor = ContextCompressor(budget_tokens=100)
        window = ConversationWindow(max_tokens=100)
        turn = ConversationTurn(role="user", content="x" * 400, token_count=96)
        window.add_turn(turn)
        assert compressor.should_compress(window) == CompressLevel.HARD_TRUNCATE
