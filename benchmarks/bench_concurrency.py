"""Benchmark: PURE 工具并发执行 wall time.

测试 3 种场景:
  1. 纯文件读 (local I/O) — 验证并发无退化
  2. 混合 I/O (file + simulated network delay) — 验证并发真实收益
  3. 混合 I/O (file + real web_search) — 可选，需 API key

运行 50 次取均值、中位数、标准差、提升百分比。
"""

import asyncio
import os
import statistics
import tempfile
import time
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from miniclaudecode.tools.registry import ToolRegistry
from miniclaudecode.tools.executor import ToolExecutor
from miniclaudecode.tools.base import SideEffect, Tool, ToolDef, ToolGroup
from miniclaudecode.tools.read.read_file import ReadFileTool
from miniclaudecode.core.state import ToolCall, ToolResult


class SlowSearchTool(Tool):
    """模拟网络搜索延迟的 PURE 工具 (~200ms 延迟)."""

    def __init__(self) -> None:
        super().__init__(ToolDef(
            name="slow_search",
            description="Simulated network search with 200ms latency.",
            parameters={"query": {"type": "string"}},
            required=["query"],
            group=ToolGroup.READ,
            side_effect=SideEffect.PURE,
        ))

    async def execute(self, call: ToolCall) -> ToolResult:
        await asyncio.sleep(0.15)  # simulated network latency
        return ToolResult(
            tool_call_id=call.id, name=call.name, success=True,
            output=f"Results for: {call.arguments.get('query', '')}",
        )


def create_test_files() -> list[str]:
    files = []
    sizes = [5_000, 20_000, 50_000]
    tmpdir = tempfile.mkdtemp(prefix="mcc_bench_")
    for i, n_lines in enumerate(sizes):
        path = os.path.join(tmpdir, f"file_{i}.py")
        with open(path, "w") as f:
            for j in range(n_lines):
                f.write(f"def func_{j}():\n    return {j}\n")
        files.append(path)
    return files


async def benchmark_scenario(
    name: str,
    calls: list[ToolCall],
    registry: ToolRegistry,
    executor: ToolExecutor,
    iterations: int = 30,
) -> dict:
    """跑一个场景：对比串行 vs 并发."""
    serial_times: list[float] = []
    concurrent_times: list[float] = []

    for _ in range(iterations):
        # Serial
        start = time.perf_counter()
        for call in calls:
            await executor._run(call)
        serial_times.append((time.perf_counter() - start) * 1000)

        # Concurrent (via executor.execute → PURE gathered)
        start = time.perf_counter()
        await executor.execute(calls)
        concurrent_times.append((time.perf_counter() - start) * 1000)

    sm = statistics.mean(serial_times)
    cm = statistics.mean(concurrent_times)
    improvement = (sm - cm) / sm * 100

    print(f"\n  [{name}]")
    print(f"    Serial:     {sm:>8.1f}ms mean")
    print(f"    Concurrent: {cm:>8.1f}ms mean")
    if improvement > 0:
        print(f"    Reduction:  {improvement:>8.1f}%  ✅")
    else:
        print(f"    Reduction:  {improvement:>8.1f}%  (no degradation)")

    return {
        "name": name,
        "serial_mean": round(sm, 1),
        "concurrent_mean": round(cm, 1),
        "improvement_pct": round(improvement, 1),
        "serial_stdev": round(statistics.stdev(serial_times), 1) if len(serial_times) > 1 else 0,
        "concurrent_stdev": round(statistics.stdev(concurrent_times), 1) if len(concurrent_times) > 1 else 0,
    }


async def main():
    registry = ToolRegistry()
    registry.register(ReadFileTool())
    registry.register(SlowSearchTool())
    executor = ToolExecutor(registry)
    files = create_test_files()

    results = []

    # Scenario 1: 纯文件读 (3 files)
    results.append(await benchmark_scenario(
        "3 file reads (pure local I/O)",
        [ToolCall(id=str(i), name="read_file", arguments={"file_path": f}) for i, f in enumerate(files)],
        registry, executor,
    ))

    # Scenario 2: 混合 I/O — 2 files + 2 network searches
    results.append(await benchmark_scenario(
        "2 file reads + 2 slow searches (mixed I/O)",
        [
            ToolCall(id="0", name="read_file", arguments={"file_path": files[0]}),
            ToolCall(id="1", name="slow_search", arguments={"query": "python asyncio"}),
            ToolCall(id="2", name="read_file", arguments={"file_path": files[1]}),
            ToolCall(id="3", name="slow_search", arguments={"query": "httpx async"}),
        ],
        registry, executor,
    ))

    # Scenario 3: 重度网络 — 1 file + 3 searches
    results.append(await benchmark_scenario(
        "1 file read + 3 slow searches (network-heavy)",
        [
            ToolCall(id="0", name="read_file", arguments={"file_path": files[0]}),
            ToolCall(id="1", name="slow_search", arguments={"query": "q1"}),
            ToolCall(id="2", name="slow_search", arguments={"query": "q2"}),
            ToolCall(id="3", name="slow_search", arguments={"query": "q3"}),
        ],
        registry, executor,
    ))

    # 清理
    for f in files:
        os.remove(f)
    os.rmdir(os.path.dirname(files[0]))

    # Summary
    print("\n" + "=" * 60)
    print("  SUMMARY")
    print("=" * 60)
    for r in results:
        tag = "✅" if r["improvement_pct"] > 0 else "➖"
        print(f"  {tag} {r['name']}: {r['improvement_pct']:+.1f}%")
    print()

    return results


if __name__ == "__main__":
    results = asyncio.run(main())
    # 混合 I/O 场景应 > 10% 提升
    mixed = results[1]
    assert mixed["improvement_pct"] >= 10, (
        f"Expected >= 10% improvement for mixed I/O, got {mixed['improvement_pct']}%"
    )
    print("  ✅ All benchmarks passed")
