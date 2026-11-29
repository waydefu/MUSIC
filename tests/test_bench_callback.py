"""裝置回呼 benchmark：每塊依 native request frames 判定截止期限。"""

from __future__ import annotations

import numpy as np

from bench_callback import _report


def test_heterogeneous_callback_deadline_is_paired_per_sample(capsys: object) -> None:
    # 第一塊 10ms 用 1ms、第二塊 100ms 用 3ms，不能把 3ms / 10ms
    # 誤報成 p99 > 25%；實際最大 ratio 10%。
    assert (
        _report(
            np.array([1.0, 3.0]),
            np.array([480, 4800], dtype=np.int32),
            48000,
            "device",
            None,
        )
        == 0
    )


def test_invalid_frame_counts_fail_closed(capsys: object) -> None:
    assert (
        _report(
            np.array([1.0]),
            np.array([0], dtype=np.int32),
            48000,
            "device",
            None,
        )
        == 2
    )
