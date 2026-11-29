"""音訊回呼上的 DSP 級聯，以及它的安全網。

這個模組本身不做任何訊號處理。它只回答一個問題：
**要在音訊回呼裡串接一連串處理器，需要哪些規則才不會把播放器弄壞？**

EQ、Spatial、Limiter 之後都掛在這裡。先把契約定死，是因為回呼執行緒的
錯誤代價特別高：一個沒接住的例外會讓 miniaudio 的產生器結束，播放停在
那裡，而 UI 完全不知道發生什麼事 —— 使用者只看到「播放器不動了」。

## 六條規則

1. :meth:`AudioProcessor.process` 一律 **in-place**，不回傳新陣列。
2. ``process()`` **不得產生可避免的穩態配置**。工作 buffer 在
   :meth:`AudioProcessor.prepare` 配好。判定標準是「穩態下不成長」而不是
   「絕對為零」—— NumPy 的 ufunc 與 CPython 內部本來就會有小型配置，
   去追那些是浪費時間。真正要擋的是「每次回呼都新建一批 ndarray／
   FFT workspace／filter buffer」。
3. latency 由各處理器自行申報，:class:`DspGraph` 負責加總。
4. 任何例外 → 整個 graph **永久**降級為 bypass。stage 在預先配置的工作區
   處理；只有整條成功才提交回呼 buffer，失敗不會洩漏部分結果。
5. 不可每次回呼重試壞掉的 stage，否則每 60 ms 拋一次例外比原本的問題更糟。
6. bypass 時 samples **完全不被觸碰** —— Hard Bypass 必須 bit-identical。

## 執行緒

``process()`` 跑在音訊回呼執行緒；其餘方法都由主執行緒呼叫。

級聯本身用**不可變的 tuple 發佈**：主執行緒換掉整條 tuple，回呼執行緒
把它一次讀進區域變數再走訪。GIL 保證屬性讀寫是原子的，所以回呼永遠看到
某個完整版本的級聯，不會看到換到一半的狀態。這與倉庫既有的「背景執行緒
只產生不可變資料」是同一個原則。

**回呼裡不做 I/O，也不印任何東西。** 降級的原因只是記下來，由主執行緒
用 :meth:`DspGraph.take_degradation` 取走再決定怎麼呈現 —— 跟
``AudioEngine.take_finished`` 是同一個模式。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, runtime_checkable

import numpy as np
import numpy.typing as npt

FloatArray = npt.NDArray[np.float32]


@runtime_checkable
class AudioProcessor(Protocol):
    """掛在回呼上的一級處理。

    實作時把上面那六條規則當硬性要求，不是建議 —— 違反其中任何一條，
    症狀都會是難以重現的爆音或斷續，而不是乾脆的錯誤。
    """

    def prepare(self, sample_rate: int, channels: int, max_frames: int) -> None:
        """在主執行緒上配置資源。取樣率或裝置變更時會再呼叫一次。

        ``max_frames`` 是 graph 工作區的單次回呼上限。較大的輸入不會呼叫
        處理器，而是保持原樣並讓 graph 降級；不可在回呼裡擴充工作區。
        """
        ...

    def process(self, buf: FloatArray) -> None:
        """在回呼執行緒上就地處理交錯的 float32 samples。"""
        ...

    def reset(self) -> None:
        """清掉與位置相關的狀態。換歌與 seek 時呼叫。"""
        ...

    @property
    def latency_frames(self) -> int:
        """這一級引入的演算法延遲（框）。沒有就回 0。"""
        ...


class SnapshotProcessor(AudioProcessor, Protocol):
    """控制參數在主執行緒捕捉，回呼只使用已發布的完整版本。"""

    def snapshot_process(self) -> Callable[[FloatArray], None]:
        ...


class DspGraph:
    """依序執行的處理器級聯，外加一張永久性的安全網。

    空的 graph（預設狀態）等同 bypass：``process`` 直接返回，
    samples 一個位元都不會變。
    """

    def __init__(self) -> None:
        self._publication: tuple[
            tuple[AudioProcessor, ...],
            tuple[int, ...],
            tuple[Callable[[FloatArray], None] | None, ...],
            tuple[tuple[int, int] | None, ...],
        ] = ((), (), (), ())
        self._snapshot_processors: tuple[SnapshotProcessor, ...] = ()
        self._reset_epochs: dict[int, int] = {}
        self._applied_epochs: dict[int, int] = {}
        # Publish the bypass state and its re-entry epoch together. The audio
        # callback alone resets history when effects are enabled again.
        self._bypass_request = (False, 0)
        self._applied_bypass_epoch = 0
        self._committed_latency_frames = 0
        self._degraded = False
        self._reason: str | None = None
        self._pending_reason: str | None = None
        self._config: tuple[int, int, int] | None = None
        self._workspace: FloatArray | None = None
        self._finite_workspace: npt.NDArray[np.bool_] | None = None
        # 每一級最後一次是用哪組參數 prepare 的。以 id 為鍵並同時留住物件本身，
        # 避免處理器被回收後 id 被別的物件重用而誤判成「已經 prepare 過」。
        # 不用 WeakKeyDictionary：dataclass 之類的處理器可能不可雜湊。
        self._prepared: dict[int, tuple[AudioProcessor, tuple[int, int, int]]] = {}

    # ------------------------------------------------------------ 狀態

    @property
    def stages(self) -> tuple[AudioProcessor, ...]:
        return self._publication[0]

    @property
    def bypass(self) -> bool:
        """使用者要求的 Hard Bypass。"""
        return self._bypass_request[0]

    @bypass.setter
    def bypass(self, value: bool) -> None:
        previous, epoch = self._bypass_request
        requested = bool(value)
        if previous and not requested:
            epoch += 1
        self._bypass_request = (requested, epoch)

    @property
    def degraded(self) -> bool:
        """是否因處理錯誤或輸入超出準備契約而永久停用。"""
        return self._degraded

    @property
    def degradation_reason(self) -> str | None:
        """降級原因。取走之後仍然留著，供診斷用。"""
        return self._reason

    @property
    def active(self) -> bool:
        """這次回呼會不會真的做事。"""
        return bool(self._publication[0]) and not self.bypass and not self._degraded

    @property
    def latency_frames(self) -> int:
        """整條級聯的演算法延遲。bypass 或降級時是 0。"""
        if not self.active:
            return 0
        return self._published_timing()[0]

    @property
    def tail_frames(self) -> int:
        """Last-input-to-last-output duration beyond the cascade's latency.

        This is *not* a replacement for latency compensation. It represents
        physical FIR/delay/STFT history after the final source sample.
        """
        return self._published_timing()[1]

    @property
    def drain_frames(self) -> int:
        """Zero-input frames needed at EOF to make the entire cascade audible."""
        latency, tail = self._published_timing()
        return latency + tail

    @property
    def committed_latency_frames(self) -> int:
        """Latency from the last successful callback, not a subsequent UI edit."""
        return self._committed_latency_frames

    def _published_timing(self) -> tuple[int, int]:
        if self._degraded or self.bypass:
            return 0, 0
        stages, _, _, timings = self._publication
        latency = 0
        tail = 0
        for stage, captured in zip(stages, timings, strict=True):
            current = captured if captured is not None else (
                stage.latency_frames,
                getattr(stage, "tail_frames", 0),
            )
            latency += current[0]
            tail += current[1]
        return latency, tail

    def take_degradation(self) -> str | None:
        """消費「剛剛降級了」這個事件。UI 輪詢一次，讀到就自動清除。

        跟 ``AudioEngine.take_finished`` 同一個模式：回呼執行緒只設旗標，
        要不要跳提示、怎麼跳，全部由主執行緒決定。
        """
        pending, self._pending_reason = self._pending_reason, None
        return pending

    # ------------------------------------------------------------ 主執行緒

    def set_stages(self, stages: tuple[AudioProcessor, ...]) -> None:
        """換掉整條級聯。

        新的處理器會立刻套用目前的 ``prepare`` 參數，這樣回呼拿到的一定是
        已經配置好的東西。整條 tuple 一次換掉，回呼不會看到中間狀態。

        **已經在跑的級絕對不再 prepare。** 以前這裡對每一級都無條件
        prepare，而 UI 每移動一格滑桿就會換一次 tuple（內容其實沒變）——
        結果每一格都把 Spatial 的輸出佇列清空、重新預填一個視窗的靜音，
        實測每次 2121 樣本（44 ms）的斷音。更糟的是 prepare 在主執行緒上
        重新配置 buffer，而回呼可能正走到一半，兩邊讀到不一致的長度就會拋
        broadcast 例外，整條 graph 永久降級。

        所以規則是：

        * 參數跟上次不同（或從沒 prepare 過）→ prepare。
        * 參數相同、但上一版 tuple 裡沒有它（被拿掉後又加回來）→ 只 reset，
          清掉它離開期間殘留的舊音訊。reset 由下一次回呼執行，不與舊回呼競爭。
        * 參數相同、而且一直在 tuple 裡 → 什麼都不做。
        """
        if self._config is not None:
            live = {id(stage) for stage in self._publication[0]}
            for stage in stages:
                record = self._prepared.get(id(stage))
                if record is None or record[0] is not stage or record[1] != self._config:
                    self._prepare_stage(stage, self._config)
                elif id(stage) not in live:
                    # 舊 callback 可能仍握有先前的 tuple；只發布 reset epoch。
                    self._reset_epochs[id(stage)] += 1
        self._publish(stages)

    def set_snapshot_processors(self, processors: tuple[SnapshotProcessor, ...]) -> None:
        """由 controller 登記共用控制的一組 processors；僅主執行緒。"""
        self._snapshot_processors = processors
        self.publish_controls()

    def publish_controls(self) -> None:
        """整組參數準備完才發布，不重設正在使用的 DSP 歷史。"""
        self._publish(self.stages)

    def _publish(self, stages: tuple[AudioProcessor, ...]) -> None:
        registered = {id(stage): stage for stage in self._snapshot_processors}
        snapshots = tuple(
            registered[id(stage)].snapshot_process() if id(stage) in registered else None
            for stage in stages
        )
        self._publication = (
            tuple(stages),
            tuple(self._reset_epochs.get(id(stage), 0) for stage in stages),
            snapshots,
            tuple(
                (stage.latency_frames, getattr(stage, "tail_frames", 0))
                if id(stage) in registered else None
                for stage in stages
            ),
        )

    def prepare(self, sample_rate: int, channels: int, max_frames: int) -> None:
        """設定格式並讓每一級預先配置。裝置換取樣率時會再呼叫。

        呼叫端要保證這時回呼沒有在跑（引擎在換取樣率前會先拆掉裝置）——
        prepare 會重新配置工作 buffer，不能與 ``process`` 同時發生。
        """
        self._config = (sample_rate, channels, max_frames)
        self._workspace = np.empty(max_frames * channels, dtype=np.float32)
        self._finite_workspace = np.empty(max_frames * channels, dtype=np.bool_)
        for stage in self._publication[0]:
            self._prepare_stage(stage, self._config)
        self.publish_controls()

    def _prepare_stage(self, stage: AudioProcessor, config: tuple[int, int, int]) -> None:
        stage.prepare(*config)
        key = id(stage)
        self._prepared[key] = (stage, config)
        self._reset_epochs.setdefault(key, 0)
        self._applied_epochs[key] = self._reset_epochs[key]

    def reset(self) -> None:
        """換歌／seek 時清掉各級的位置相關狀態。

        **不會**解除降級。降級代表有處理器真的壞了，換一首歌不會把它修好；
        要解除必須明確呼叫 :meth:`clear_degradation`。
        """
        for stage in self._publication[0]:
            stage.reset()
            self._applied_epochs[id(stage)] = self._reset_epochs.get(id(stage), 0)
        self._applied_bypass_epoch = self._bypass_request[1]
        self._committed_latency_frames = 0
        # Some processors implement reset by publishing a fresh generation
        # (not mutating the callback-owned history). Previously captured
        # snapshot closures would keep invoking the *old* generation after
        # seek, allowing the previous track's EQ FIR tail to replay.
        # reset() is permitted only after the callback/device has stopped.
        self.publish_controls()

    def clear_degradation(self) -> None:
        """重設所有級的歷史後解除降級。

        只能在音訊 callback 已停止、故障處理器已修復或換新後呼叫。單純清旗標
        會讓失敗前已推進一半的處理器歷史被重新使用，造成不連續或錯誤輸出。
        """
        if not self._degraded:
            return
        self.reset()
        self._degraded = False
        self._reason = None
        self._pending_reason = None

    # ------------------------------------------------------------ 回呼執行緒

    def process(self, buf: FloatArray) -> None:
        """就地跑完整條級聯。**這個方法永遠不會拋例外。**

        先把輸入複製到 prepare 時配置的工作區。只有所有 stage 成功才提交回
        呼 buffer；任何一級出錯或容量不足都保持原樣送出並永久降級。
        """
        bypass, bypass_epoch = self._bypass_request
        if bypass or self._degraded:
            self._committed_latency_frames = 0
            return
        stages, epochs, processors, timings = self._publication
        if not stages:
            self._committed_latency_frames = 0
            return

        if buf.size == 0:
            return

        workspace = self._workspace
        finite = self._finite_workspace
        if workspace is None or finite is None:
            self._mark_degraded("DSP graph has no prepared workspace")
            return
        if buf.size > workspace.size:
            self._mark_degraded("DSP buffer exceeds prepared capacity")
            return
        if (
            buf.dtype != np.float32
            or buf.ndim != 1
            or not buf.flags.c_contiguous
            or not buf.flags.writeable
        ):
            self._mark_degraded("DSP input must be a writable contiguous float32 vector")
            return

        working = workspace[: buf.size]
        try:
            np.copyto(working, buf)
            reentry = bypass_epoch != self._applied_bypass_epoch
            for stage, epoch, processor in zip(stages, epochs, processors, strict=True):
                key = id(stage)
                if reentry or self._applied_epochs.get(key, 0) != epoch:
                    # Callback-owned state may be cleared here without
                    # republishing its UI-side parameter generation. EQ's
                    # reset() intentionally only publishes a future reset,
                    # which cannot be seen by this block's captured closure.
                    getattr(stage, "reset_for_callback", stage.reset)()
                    self._applied_epochs[key] = epoch
                if processor is None:
                    stage.process(working)
                else:
                    processor(working)
            # A stage may be individually non-finite even with finite input.
            # Reject the whole graph transaction instead of committing NaNs.
            np.isfinite(working, out=finite[: buf.size])
            if not bool(finite[: buf.size].all()):
                raise ValueError("DSP stage produced non-finite samples")
        # 這裡故意攔下所有 Exception。整個模組存在的理由就是「不讓任何東西
        # 逃到回呼外面」—— 逃出去的下場是產生器結束、播放靜靜停住。
        except Exception as exc:
            self._mark_degraded(f"{type(exc).__name__}: {exc}")
            return

        np.copyto(buf, working)
        self._applied_bypass_epoch = bypass_epoch
        self._committed_latency_frames = sum(
            captured[0] if captured is not None else stage.latency_frames
            for stage, captured in zip(stages, timings, strict=True)
        )

    def _mark_degraded(self, reason: str) -> None:
        """記下回呼故障；先發布診斷資料，再讓其他執行緒看到降級旗標。"""
        self._reason = reason
        self._pending_reason = reason
        self._degraded = True
        self._committed_latency_frames = 0
