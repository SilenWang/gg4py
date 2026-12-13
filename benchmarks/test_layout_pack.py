"""SIL-1218 · B2-PACK 性能门槛（`pixi run bench:layout-pack`，不挂 CI 门禁）。

计划 §5.4 的两条口径：

* **1k 圆 ≤ 1 s，留 20% 余量** → 这里断言 1.2 s；取 3 次里最好的一次，避免把
  runner 的抖动（GC / CPU 降频 / 邻居进程）当成功能失败。
* **5k 圆是硬上限**：只要求不崩、不卡死，不比时间；`HANG_GUARD_SECONDS` 是
  「跑完再判」的上限——超过 180 s 判失败。真挂死（跑不完）时到不了这条断言，
  由 pytest / CI 的进程超时兜底。

数据用 `lognormal` 的半径分布（packcircles 示例的常见形状），随机数种子固定，
所以「复跑」的输入也一致。性能数字同步记在 `docs/notes/layout.md`。
"""

from __future__ import annotations

import time

import numpy as np

from ggcore.layout.pack import pack_circles

#: 1k 圆的门禁：1 s × 1.2。
BUDGET_1K_SECONDS = 1.2
#: 5k 圆跑完后超过这个秒数判失败；不是性能门槛。
HANG_GUARD_SECONDS = 180.0
#: 3 次里取最好的一次（`pytest-benchmark` 的口径也一样：不是均值）。
RUNS = 3


def _values(count: int, *, seed: int = 1218) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return rng.lognormal(mean=0.0, sigma=0.75, size=count)


def _best_seconds(values: np.ndarray, runs: int = RUNS) -> float:
    best = float("inf")
    for _ in range(runs):
        started = time.perf_counter()
        pack_circles(values)
        best = min(best, time.perf_counter() - started)
    return best


def test_pack_1k_within_budget(capsys) -> None:
    values = _values(1000)
    pack_circles(values)  # 预热：把 import / BLAS / numpy 首次分配排除在计时外
    elapsed = _best_seconds(values)
    with capsys.disabled():
        print(
            f"pack 1k: best={elapsed * 1000:.1f} ms "
            f"(budget={BUDGET_1K_SECONDS * 1000:.0f} ms = 1 s + 20%)"
        )
    assert elapsed <= BUDGET_1K_SECONDS, f"1k 圆用了 {elapsed:.3f}s > {BUDGET_1K_SECONDS}s"


def test_pack_5k_completes_without_hanging(capsys) -> None:
    values = _values(5000)
    started = time.perf_counter()
    result = pack_circles(values)
    elapsed = time.perf_counter() - started

    assert result.n == 5000
    extent = float(np.max(np.hypot(result.x, result.y) + result.r))
    assert extent <= result.root_radius + 1e-9
    # 半径比在 5k 规模上不能因为浮点累积而漂掉。
    ratios = result.r / np.sqrt(result.value)
    assert float(np.max(np.abs(ratios / ratios[0] - 1.0))) <= 1e-12
    with capsys.disabled():
        print(f"pack 5k: {elapsed:.2f}s（硬上限只要求不崩；超过 {HANG_GUARD_SECONDS:.0f}s 判失败）")
    assert elapsed <= HANG_GUARD_SECONDS, (
        f"5k 圆超过 {HANG_GUARD_SECONDS:.0f}s 上限：{elapsed:.1f}s"
    )
