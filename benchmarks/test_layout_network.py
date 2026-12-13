"""SIL-1225 · B3-NETWORK 性能门槛（`pixi run bench:layout-network`，不挂 CI 门禁）。

计划 §6.4 的口径：**10k 节点 / 50k 边，FR 布局 ≤ 1.5 s**。这里断言完整入口
`network_layout()`（含水平抽样远场 + 近场斥力 + 重叠消除 + 节点/边表装配），
不是只量力循环；取 3 次里最好的一次，避免把 runner 的抖动（GC / CPU 降频 /
邻居进程）当成功能失败。

大图的 FR 走「确定性抽样远场 + 空间网格近场」近似路径（默认
:data:`~ggcore.layout.network.LARGE_ITERATIONS` 轮），小图走精确 O(n²) 路径；
两档的差异与取舍写在 `docs/notes/layout.md`。性能数字同步记在该文件。

数据是固定种子的 ER 风格随机图（n=10000、m=50000），不依赖外部文件；`--only`
或单独跑 `pytest benchmarks/test_layout_network.py` 都可复现。
"""

from __future__ import annotations

import time

import numpy as np

from ggcore.layout.network import (
    LARGE_ITERATIONS,
    circle_positions,
    layered_positions,
    network_layout,
)

#: 10k / 50k 的验收上限（秒）。
BUDGET_SECONDS = 1.5
#: 3 次里取最好的一次（不是均值；与 `bench:layout-pack` 同口径）。
RUNS = 3
#: 预热一次，把 import / numpy 首次分配 / 字体等一次性成本排除在计时外。
WARMUP = True

NODES = tuple(f"node-{index}" for index in range(10_000))
_RNG = np.random.default_rng(1225)
_EDGES = _RNG.integers(0, len(NODES), size=(50_000, 2), dtype=np.int64)
_EDGES = _EDGES[_EDGES[:, 0] != _EDGES[:, 1]]


def _best_layout_seconds(layout: str) -> float:
    if WARMUP:
        network_layout(NODES, _EDGES, layout=layout)
    best = float("inf")
    for _ in range(RUNS):
        started = time.perf_counter()
        result = network_layout(NODES, _EDGES, layout=layout)
        best = min(best, time.perf_counter() - started)
        assert result.meta["n_nodes"] == len(NODES)
        assert result.meta["n_edges"] == len(_EDGES)
    return best


def test_fr_10k_nodes_50k_edges_within_budget(capsys) -> None:
    elapsed = _best_layout_seconds("fr")
    with capsys.disabled():
        print(
            f"network fr 10k/50k: best={elapsed * 1000:.1f} ms "
            f"(budget={BUDGET_SECONDS * 1000:.0f} ms, iterations={LARGE_ITERATIONS})"
        )
    assert elapsed <= BUDGET_SECONDS, f"FR 10k 节点 / 50k 边用了 {elapsed:.3f}s > {BUDGET_SECONDS}s"


def test_circle_and_layered_10k_are_fast(capsys) -> None:
    """circle / layered 是 O(n + m) 的解析布局，同样要留在同一预算内。"""
    circle = _best_layout_seconds("circle")
    layered = _best_layout_seconds("layered")
    with capsys.disabled():
        print(f"network circle 10k: {circle * 1000:.1f} ms; layered 10k: {layered * 1000:.1f} ms")
    assert circle <= BUDGET_SECONDS
    assert layered <= BUDGET_SECONDS


def test_core_functions_are_vectorised_at_10k(capsys) -> None:
    """底层入口也按同一份输入量：`circle_positions()` / `layered_positions()`。"""
    started = time.perf_counter()
    positions = circle_positions(len(NODES))
    circle = time.perf_counter() - started
    started = time.perf_counter()
    layered = layered_positions(len(NODES), _EDGES)
    layered_elapsed = time.perf_counter() - started
    assert positions.shape == (len(NODES), 2)
    assert layered.shape == (len(NODES), 2)
    with capsys.disabled():
        print(f"core circle: {circle * 1000:.1f} ms; core layered: {layered_elapsed * 1000:.1f} ms")
    assert circle <= BUDGET_SECONDS
    assert layered_elapsed <= BUDGET_SECONDS
