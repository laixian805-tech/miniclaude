"""Web search tool — 多后端 + 自动回退.

后端:
  - duckduckgo: 免费, 无需 key, 海外可用
  - bing:       需要 Azure API key, 国内可用, 每月 1000 次免费
  - serpapi:    需要 API key, Google 结果
  - auto:       自动检测可用后端 (默认)
  - llm:        LLM 训练知识兜底 (必然可用, 标注为 outdated)

配置 (.env):
  MCC_SEARCH_BACKEND=auto      # 或 duckduckgo / bing / serpapi
  MCC_SEARCH_API_KEY=xxx       # Bing 或 SerpAPI 的 key
  MCC_SEARCH_REGION=zh-CN      # 搜索区域
"""

import json
import os
import re
from datetime import datetime, timezone, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx

from ..base import SideEffect, Tool, ToolDef, ToolGroup
from ...core.state import ToolCall, ToolResult

# ── 后端 URL ──
DDG_API = "https://api.duckduckgo.com/"
DDG_LITE = "https://lite.duckduckgo.com/lite/"
BING_API = "https://api.bing.microsoft.com/v7.0/search"
SERPAPI_API = "https://serpapi.com/search"


class WebSearchTool(Tool):
    """搜索互联网信息, 多后端自动选择."""

    def __init__(self, config: object = None, llm_backend: object = None) -> None:
        self._cfg = config
        self._llm = llm_backend
        self._beijing_tz = timezone(timedelta(hours=8))
        super().__init__(ToolDef(
            name="web_search",
            description=(
                "Search the web for current information. Use for real-time data "
                "(stock prices, news, weather), API documentation, error solutions, "
                "or any external knowledge. Returns titles, URLs, and snippets."
            ),
            parameters={
                "query": {
                    "type": "string",
                    "description": "Search query. Be specific. For real-time data, include time context (e.g. 'gold price today 2026-06-12').",
                },
                "max_results": {
                    "type": "integer",
                    "description": "Maximum results (default: 5, max: 10).",
                },
            },
            required=["query"],
            group=ToolGroup.READ,
            side_effect=SideEffect.PURE,
        ))

    async def execute(self, call: ToolCall) -> ToolResult:
        query = str(call.arguments["query"])
        max_results = min(int(call.arguments.get("max_results", 5)), 10)

        if not query.strip():
            return ToolResult(tool_call_id=call.id, name=call.name,
                              success=False, error="Empty search query.")

        backend = self._get_backend()

        # Try configured backend → fallback to LLM
        results: list[dict[str, str]] = []
        source = "web"

        if backend in ("duckduckgo", "auto"):
            results = await self._search_ddg(query, max_results)

        if not results and backend in ("bing", "auto"):
            results = await self._search_bing(query, max_results)

        if not results and backend in ("serpapi", "auto"):
            results = await self._search_serpapi(query, max_results)

        # LLM knowledge fallback
        if not results:
            results = await self._search_llm(query, max_results)
            source = "model_knowledge"

        # Format output
        now_str = datetime.now(self._beijing_tz).strftime("%Y-%m-%d %H:%M:%S")
        header = f"Search: **{query}** | Time: {now_str} CST | Source: {source}\n"

        if source == "model_knowledge":
            header += (
                "[dim](Web search unavailable in current network. "
                "Using model training knowledge — may be outdated for real-time data. "
                "Tip: set MCC_SEARCH_BACKEND=bing and MCC_SEARCH_API_KEY=xxx for live search)[/]\n\n"
            )
        else:
            header += "\n"

        if not results:
            header += "(no results found)"

        output = header + "\n".join(
            f"{i+1}. **{r['title']}**\n"
            f"   {r['snippet'][:400]}\n"
            f"   {r.get('url', '')}"
            for i, r in enumerate(results)
        )
        return ToolResult(tool_call_id=call.id, name=call.name, success=True, output=output)

    # ── Backend dispatch ──

    def _get_backend(self) -> str:
        cfg = self._load_config()
        if cfg:
            return str(getattr(cfg, "search_backend", "auto")).lower()
        return os.getenv("MCC_SEARCH_BACKEND", "auto").lower()

    def _get_api_key(self) -> str:
        cfg = self._load_config()
        if cfg:
            return str(getattr(cfg, "search_api_key", ""))
        return os.getenv("MCC_SEARCH_API_KEY", "")

    def _get_region(self) -> str:
        cfg = self._load_config()
        if cfg:
            return str(getattr(cfg, "search_region", "zh-CN"))
        return os.getenv("MCC_SEARCH_REGION", "zh-CN")

    def _load_config(self) -> object | None:
        if self._cfg:
            return self._cfg
        try:
            from ...config import Config
            return Config()
        except Exception:
            return None

    # ── DuckDuckGo ──

    async def _search_ddg(self, query: str, max_results: int) -> list[dict[str, str]]:
        try:
            async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as c:
                results = await self._ddg_api(c, query, max_results)
                if len(results) < max_results:
                    lite = await self._ddg_lite(c, query)
                    seen = {r["url"] for r in results}
                    for r in lite:
                        if r["url"] not in seen and len(results) < max_results:
                            results.append(r)
                            seen.add(r["url"])
                return results
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout):
            return []

    async def _ddg_api(self, c: httpx.AsyncClient, q: str, n: int) -> list[dict[str, str]]:
        try:
            r = await c.get(DDG_API, params={"q": q, "format": "json", "no_html": "1"})
            data = r.json()
        except Exception:
            return []
        results = []
        if data.get("AbstractText") and data.get("AbstractURL"):
            results.append({"title": data.get("Heading", q), "snippet": data["AbstractText"][:500], "url": data["AbstractURL"]})
        for t in data.get("RelatedTopics", [])[:n - len(results)]:
            if isinstance(t, dict) and t.get("Text"):
                results.append({"title": t["Text"].split(" - ")[0][:100], "snippet": t["Text"][:500], "url": t.get("FirstURL", "")})
        return results

    async def _ddg_lite(self, c: httpx.AsyncClient, q: str) -> list[dict[str, str]]:
        try:
            r = await c.get(DDG_LITE, params={"q": q}, headers={"User-Agent": "MiniClaudeCode/0.1"})
            html = r.text
        except Exception:
            return []
        results = []
        for row in re.split(r'<tr[^>]*class="result-snippet"[^>]*>', html)[1:]:
            m = re.search(r'<a[^>]*href="([^"]+)"[^>]*>(.+?)</a>', row, re.DOTALL)
            if not m:
                continue
            url, title = m.group(1), _strip_html(m.group(2)).strip()
            sm = re.search(r'<span[^>]*class="snippet"[^>]*>(.+?)</span>', row, re.DOTALL)
            snippet = _strip_html(sm.group(1)).strip() if sm else ""
            if url and title:
                results.append({"title": title[:200], "snippet": snippet[:500], "url": url})
        return results

    # ── Bing (国内可用) ──

    async def _search_bing(self, query: str, max_results: int) -> list[dict[str, str]]:
        api_key = self._get_api_key()
        if not api_key:
            return []  # 没配 key, 跳过

        headers = {"Ocp-Apim-Subscription-Key": api_key}
        params = {"q": query, "count": max_results, "mkt": self._get_region(), "textFormat": "Raw"}

        try:
            async with httpx.AsyncClient(timeout=10.0) as c:
                r = await c.get(BING_API, headers=headers, params=params)
                r.raise_for_status()
                data = r.json()
        except Exception:
            return []

        results = []
        for item in data.get("webPages", {}).get("value", [])[:max_results]:
            results.append({
                "title": item.get("name", query)[:200],
                "snippet": item.get("snippet", "")[:500],
                "url": item.get("url", ""),
            })
        return results

    # ── SerpAPI ──

    async def _search_serpapi(self, query: str, max_results: int) -> list[dict[str, str]]:
        api_key = self._get_api_key()
        if not api_key:
            return []

        params = {"q": query, "api_key": api_key, "num": max_results, "engine": "google"}

        try:
            async with httpx.AsyncClient(timeout=10.0) as c:
                r = await c.get(SERPAPI_API, params=params)
                r.raise_for_status()
                data = r.json()
        except Exception:
            return []

        results = []
        for item in data.get("organic_results", [])[:max_results]:
            results.append({
                "title": item.get("title", query)[:200],
                "snippet": item.get("snippet", "")[:500],
                "url": item.get("link", ""),
            })
        return results

    # ── LLM Fallback ──

    async def _search_llm(self, query: str, max_results: int) -> list[dict[str, str]]:
        """Use LLM training knowledge as last resort."""
        if self._llm is None:
            try:
                from ...config import Config
                from ...llm.anthropic import AnthropicBackend
                cfg = Config()
                if cfg.anthropic_api_key:
                    self._llm = AnthropicBackend(
                        api_key=cfg.anthropic_api_key,
                        model=cfg.llm.model,
                        base_url=cfg.llm.base_url,
                        max_tokens=1024,
                    )
            except Exception:
                return []

        if self._llm is None:
            return []

        now_str = datetime.now(self._beijing_tz).strftime("%Y-%m-%d %H:%M:%S CST")
        prompt = (
            f"Current time: {now_str}\n"
            f"Search query: \"{query}\"\n\n"
            f"Provide up to {max_results} search results as a JSON array. "
            f"Use your training knowledge to provide FACTUAL information. "
            f"Each result: title, snippet (2-3 factual sentences), url (real URLs only, "
            f"e.g. wikipedia.org, docs.python.org, github.com, bloomberg.com).\n\n"
            f"CRITICAL: If the query is about current/recent events, prices, or news "
            f"that you may not have up-to-date knowledge of, PREFER to say so rather "
            f"than providing potentially wrong information.\n\n"
            f"Return ONLY a valid JSON array, no other text:\n"
            f'[{{"title": "...", "snippet": "...", "url": "..."}}]'
        )

        try:
            resp = await self._llm.chat(
                messages=[{"role": "user", "content": prompt}],
                tools=[],
                system_prompt=(
                    "You are a precise search engine returning JSON. "
                    "Be factual. Never invent information. "
                    "If unsure about real-time data, set snippet to "
                    "'[Real-time data unavailable - use live search]'."
                ),
            )
            text = resp.text or ""
            m = re.search(r'\[.*\]', text, re.DOTALL)
            if m:
                return json.loads(m.group(0))[:max_results]
        except Exception:
            pass
        return []


def _strip_html(text: str) -> str:
    for entity, char in [("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"'), ("&#x27;", "'")]:
        text = text.replace(entity, char)
    return re.sub(r'<[^>]+>', '', text)
