"""上下文管道 — 事件驱动的上下文组装.

订阅 STEP_OBSERVED 事件, 返回 ContextBundle.
阶段: 记忆检索 → 文件相关性 → 新鲜度 → 摘要
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from miniclaudecode.runtime.signals import Event, Signal

if TYPE_CHECKING:
    from miniclaudecode.runtime.event_bus import EventBus
    from miniclaudecode.memory.database import MemoryDatabase
    from miniclaudecode.memory.store import MemoryStore
    from miniclaudecode.memory.summaries import SummaryStore
    from miniclaudecode.context.freshness import FreshnessTracker

logger = logging.getLogger(__name__)


@dataclass
class ContextBundle:
    """组装完成的上下文."""
    memory_results: list[dict] = field(default_factory=list)
    file_results: list[dict] = field(default_factory=list)
    stale_files: list[str] = field(default_factory=list)
    latest_summary: dict | None = None
    file_tree: list[str] = field(default_factory=list)


class ContextPipeline:
    """事件驱动的上下文管道.

    订阅 STEP_OBSERVED, 顺序执行:
      1. Memory retrieval (FTS5 search)
      2. File relevance (FTS5 file search)
      3. Freshness check
      4. Summary loading
    """

    def __init__(self, event_bus: "EventBus", *,
                 memory_store: "MemoryStore | None" = None,
                 memory_db: "MemoryDatabase | None" = None,
                 freshness: "FreshnessTracker | None" = None,
                 summary_store: "SummaryStore | None" = None,
                 prefetcher: Any = None) -> None:
        self._event_bus = event_bus
        self._memory_store = memory_store
        self._memory_db = memory_db
        self._freshness = freshness
        self._summary_store = summary_store
        self._prefetcher = prefetcher

    async def initialize(self) -> None:
        """订阅到事件总线."""
        await self._event_bus.subscribe(Signal.STEP_OBSERVED, self.on_step_observed)

    async def on_step_observed(self, event: Event) -> ContextBundle | None:
        """STEP_OBSERVED 事件处理 — 组装并返回上下文."""
        query = event.payload.get("query", "")
        session_id = event.session_id
        bundle = ContextBundle()

        # 1. Memory retrieval
        if self._memory_store and query:
            try:
                bundle.memory_results = self._memory_store.search(query, limit=10)
            except Exception as exc:
                logger.debug("Memory search failed: %s", exc)

        # 2. File relevance (FTS5 file search)
        if self._memory_db and query:
            try:
                bundle.file_results = self._memory_db.search_files(query, top_k=5)
            except Exception as exc:
                logger.debug("File search failed: %s", exc)

        # 3. Freshness check
        if self._freshness:
            try:
                stale = self._freshness.check_staleness()
                bundle.stale_files = [getattr(s, "file_path", str(s)) for s in stale]
            except Exception:
                pass

        # 4. Summary loading
        if self._summary_store:
            try:
                bundle.latest_summary = self._summary_store.get_latest(session_id)
            except Exception:
                pass

        return bundle
