"""以 miniaudio 為核心的播放引擎。

**絕對不要改用 ``miniaudio.decode_file``。** 它內部把路徑用
``sys.getfilesystemencoding()`` 編成 bytes 再交給 C 的 ``fopen``，
在 Windows 上會以 ANSI 代碼頁解讀，只要路徑含非 ASCII 字元就會回
``MA_DOES_NOT_EXIST(-7)``。已實測：``D:\\音樂撥放器\\…`` 全數失敗。
``stream_file`` 走的是另一個 C 入口，中文路徑正常，而且支援 ``seek_frame``。
``tests/test_engine.py`` 有一條專門守這件事的回歸測試。

為什麼不用 Qt 的 QMediaPlayer：它拿不到 PCM，頻譜與音質分析就只能造假。
"""

from __future__ import annotations

import array
import contextlib
import math
import threading
from collections.abc import Generator
from enum import StrEnum
from typing import Any

import miniaudio
import numpy as np
import numpy.typing as npt

from aurora import APP_NAME
from aurora.audio.analyzer import Analyzer
from aurora.core.constants import (
    CALLBACK_FRAMES_HEADROOM,
    FALLBACK_SAMPLE_RATE,
    FRAMES_PER_CHUNK,
    OUTPUT_CHANNELS,
    VOLUME_RAMP_FRAMES,
)
from aurora.core.dsp_graph import DspGraph
from aurora.core.models import AudioFormat

FloatArray = npt.NDArray[np.float32]

#: 裝置緩衝長度。miniaudio 預設 200ms 對視覺化來說延遲太明顯；
#: 60ms 在 Python 回呼下實測仍然穩定，再低就容易斷續。
_BUFFER_MSEC = 60


class TransportState(StrEnum):
    """解碼器、裝置與媒體選擇的狀態，不以 path 猜測是否還能播放。"""

    EMPTY = "empty"
    LOADED = "loaded"
    PLAYING = "playing"
    PAUSED = "paused"
    ENDED = "ended"
    FAILED = "failed"


class AudioEngine:
    """單曲播放器：載入 → 播放／暫停 → 跳轉 → 播畢通知。

    所有公開方法都可以從 Qt 主執行緒安全呼叫。內部狀態以 ``RLock`` 保護，
    音訊回呼只會碰 :meth:`_process` 與少數純量屬性。
    """

    def __init__(self, sample_rate: int | None = None) -> None:
        self._lock = threading.RLock()
        self._sample_rate = sample_rate or FALLBACK_SAMPLE_RATE
        if not 8000 <= self._sample_rate <= 384000:
            raise ValueError("Audio sample_rate must be 8000..384000 Hz")
        self._channels = OUTPUT_CHANNELS

        self._device: miniaudio.PlaybackDevice | None = None
        self._callback: Generator[Any, int, None] | None = None
        self._path: str | None = None
        self._duration = 0.0

        self._frames_played = 0
        self._source_frames = 0
        self._seek_origin = 0
        self._heard_frames = 0
        self._state = TransportState.EMPTY
        self._generation = 0
        self._finished: int | None = None
        self._transport_error: tuple[int, str] | None = None
        self._invalid_samples = 0
        self._callback_requested_frames = 0
        self._finite_mask = np.empty(self._max_callback_frames() * self._channels, dtype=np.bool_)

        self._volume = 1.0
        self._applied_volume = 1.0
        self._muted = False
        self._volume_initialized = False
        self._gain_target = 1.0
        self._gain_ramp_remaining = 0
        self._gain_ramp_step = 0.0
        self._gain_ramp_indices = np.arange(1, VOLUME_RAMP_FRAMES + 1, dtype=np.float32)
        self._gain_ramp_buffer = np.empty(
            max(VOLUME_RAMP_FRAMES, self._max_callback_frames()), dtype=np.float32
        )

        self.analyzer = Analyzer(self._sample_rate, self._channels)
        #: 回呼上的 DSP 級聯。預設是空的 —— 空 graph 等同 bypass，
        #: 訊號逐位元原樣通過。EQ、Spatial 之後掛在這裡。
        self.graph = DspGraph()
        self.graph.prepare(self._sample_rate, self._channels, self._max_callback_frames())

    # ------------------------------------------------------------ 狀態

    @property
    def sample_rate(self) -> int:
        return self._sample_rate

    @property
    def output_format(self) -> AudioFormat:
        """引擎實際跑的格式。音質面板用它顯示訊號鏈中段。"""
        return AudioFormat(self._sample_rate, self._channels, 32, is_float=True)

    @property
    def processing_latency_frames(self) -> int:
        """DSP 級聯引入的演算法延遲（框）。空 graph 時是 0。

        :attr:`position` 已經扣掉它。以前這裡寫「還沒有任何處理器，延遲恆為 0，
        真正接上時要連同 position 一起改」—— EQ、Spatial、限幅器接上之後延遲
        最多約 55 ms（48k 下 2048 + 511 + 64 框），那一步卻沒有跟著做，歌詞與
        進度條就一直比耳朵聽到的早那麼多。
        """
        return self.graph.latency_frames

    def _max_callback_frames(self) -> int:
        """單次回呼的預期框數上限，給 graph 預先配置用。

        裝置緩衝是 ``_BUFFER_MSEC`` 毫秒，所以一次回呼大約就是那麼多框
        （48 kHz × 60 ms = 2880）。乘上餘裕係數是因為這只是提示：離線推進
        （:meth:`pump`）可以送任意大小，而某些驅動也會給比名目值更大的塊。
        """
        nominal = self._sample_rate * _BUFFER_MSEC // 1000
        return max(FRAMES_PER_CHUNK, nominal) * CALLBACK_FRAMES_HEADROOM

    @property
    def path(self) -> str | None:
        return self._path

    @property
    def duration(self) -> float:
        return self._duration

    @property
    def position(self) -> float:
        """**聽得到的**播放位置（秒）。由送進 DSP 的樣本數推算，不是牆鐘時間。

        送進 DSP 的樣本要再過 :attr:`processing_latency_frames` 才會出來，所以
        扣掉它才是此刻耳朵聽到的位置；歌詞對齊、續播位置與換取樣率時的接續點
        都以它為準。裝置緩衝（約 60 ms）不在這裡 —— 那一段開不開音效都一樣，
        而且 miniaudio 不回報實際值。
        """
        if not self._sample_rate:
            return 0.0
        return self._heard_frames / self._sample_rate

    @property
    def state(self) -> TransportState:
        return self._state

    @property
    def is_playing(self) -> bool:
        return self._state is TransportState.PLAYING

    @property
    def invalid_samples(self) -> int:
        """來源 PCM 中被置零的非有限樣本數；曲目／seek 重設。"""
        return self._invalid_samples

    @property
    def volume(self) -> float:
        return self._volume

    @volume.setter
    def volume(self, value: float) -> None:
        if np.isfinite(value):
            self._volume = min(max(float(value), 0.0), 1.0)

    @property
    def muted(self) -> bool:
        return self._muted

    @muted.setter
    def muted(self, value: bool) -> None:
        self._muted = bool(value)

    @property
    def _target_gain(self) -> float:
        return 0.0 if self._muted else self._volume

    def take_finished(self) -> bool:
        """一次性消費目前串流的自然結尾。在 UI 執行緒停止已耗盡的裝置。"""
        with self._lock:
            if self._finished != self._generation:
                return False
            self._finished = None
            return self._close_device()

    def take_transport_error(self) -> str | None:
        """一次性消費錯誤；解碼回呼不直接停止 native 裝置或發 Qt signal。"""
        with self._lock:
            event = self._transport_error
            if event is None:
                return None
            self._transport_error = None
            if event[0] != self._generation:
                return None
            if self._state is TransportState.FAILED:
                self._teardown_device()
            return event[1]

    def _mark_failed(self, reason: str, generation: int | None = None) -> None:
        # 音訊執行緒僅發布狀態；不等待主執行緒的 RLock。
        if generation is not None and generation != self._generation:
            return
        self._finished = None
        self._transport_error = (self._generation, reason)
        self._state = TransportState.FAILED

    # ------------------------------------------------------------ 裝置

    def configure_output(self, sample_rate: int) -> bool:
        """重建裝置／解碼器；只有整個切換成功才回 True。"""
        with self._lock:
            if sample_rate == self._sample_rate or not 8000 <= sample_rate <= 384000:
                return False
            resume_at = self.position if self._path else 0.0
            was_playing = self.is_playing
            previous_rate = self._sample_rate
            if not self._teardown_device():
                return False

            # 先 prepare 目的格式；如果打開失敗，恢復舊格式並明確停在 FAILED，
            # QualityController 才不會把「只修改一個整數」當作已對齊。
            try:
                self._prepare_format(sample_rate)
                if self._path is not None:
                    if not self._rebuild_stream(int(resume_at * sample_rate)):
                        raise miniaudio.MiniaudioError("could not rebuild stream")
                    if was_playing and not self.play():
                        raise miniaudio.MiniaudioError("could not restart stream")
            except (miniaudio.MiniaudioError, OSError, ValueError, OverflowError) as exc:
                if self._teardown_device():
                    self._prepare_format(previous_rate)
                    self._set_position(int(resume_at * previous_rate))
                self._mark_failed(f"Output format change failed: {exc}")
                return False
            if self._path is None:
                self._state = TransportState.EMPTY
            return True

    def _prepare_format(self, sample_rate: int) -> None:
        self._sample_rate = sample_rate
        self.analyzer.reconfigure(sample_rate, self._channels)
        self.graph.prepare(sample_rate, self._channels, self._max_callback_frames())
        self._finite_mask = np.empty(self._max_callback_frames() * self._channels, dtype=np.bool_)
        self._prepare_gain_ramp_buffer()
        self._reset_volume_ramp()

    def _ensure_device(self) -> miniaudio.PlaybackDevice | None:
        if self._device is not None:
            return self._device
        try:
            self._device = miniaudio.PlaybackDevice(
                output_format=miniaudio.SampleFormat.FLOAT32,
                nchannels=self._channels,
                sample_rate=self._sample_rate,
                buffersize_msec=_BUFFER_MSEC,
                app_name=APP_NAME,
            )
        except (miniaudio.MiniaudioError, OSError):
            self._device = None
        return self._device

    def _close_device(self) -> bool:
        """只在主執行緒呼叫；即使 stop 失敗也必須嘗試 close。"""
        device = self._device
        if device is None:
            return True
        with contextlib.suppress(miniaudio.MiniaudioError, OSError):
            device.stop()
        try:
            device.close()
        except (miniaudio.MiniaudioError, OSError) as exc:
            self._mark_failed(f"Audio device close failed: {exc}")
            # 無法保證舊 callback 退出，不可重配 DSP 或關閉正在執行的 generator。
            return False
        self._device = None
        return True

    def _teardown_device(self) -> bool:
        if not self._close_device():
            return False
        self._generation += 1
        self._finished = None
        self._transport_error = None
        callback, self._callback = self._callback, None
        if callback is not None:
            with contextlib.suppress(miniaudio.MiniaudioError, OSError, ValueError):
                callback.close()
        return True

    def _set_position(self, seek_frame: int) -> None:
        self._frames_played = self._source_frames = self._seek_origin = self._heard_frames = max(
            0, seek_frame
        )
        self._invalid_samples = 0

    # ------------------------------------------------------------ 載入

    def load(self, path: str, duration_sec: float = 0.0) -> bool:
        """載入曲目但不開始播放；失敗不保留無效的媒體選擇。"""
        with self._lock:
            if not self.unload():
                return False
            self._path = path
            self._duration = (
                duration_sec
                if math.isfinite(duration_sec) and duration_sec > 0
                else (_probe_duration(path))
            )
            if not self._rebuild_stream(0):
                self._path = None
                self._duration = 0.0
                return False
            return True

    def _rebuild_stream(self, seek_frame: int) -> bool:
        """建立解碼器，呼叫者已停止／銷毀舊裝置與串流。"""
        if self._path is None:
            return False
        try:
            source = miniaudio.stream_file(
                self._path,
                output_format=miniaudio.SampleFormat.FLOAT32,
                nchannels=self._channels,
                sample_rate=self._sample_rate,
                # miniaudio 1.71 的解碼 buffer 是 max(frames_to_read, 16384)；
                # 必須涵蓋高取樣率實際裝置的 callback headroom。
                frames_to_read=max(FRAMES_PER_CHUNK, self._max_callback_frames()),
                seek_frame=max(0, seek_frame),
            )
        except (miniaudio.MiniaudioError, OSError) as exc:
            self._mark_failed(f"Audio decoding setup failed: {exc}")
            return False

        self._set_position(seek_frame)
        self._reset_volume_ramp()
        self.analyzer.reset_track()
        self.graph.reset()
        self._finished = None
        self._transport_error = None
        self._state = TransportState.LOADED
        callback = self._stream_callback(source, self._generation)
        next(callback)
        self._callback = callback
        return True

    def _stream_callback(
        self, source: Generator[array.array[float], int, None], generation: int
    ) -> Generator[bytes, int, None]:
        """由 native device 呼叫：分開真實 PCM、DSP 尾音及失敗事件。

        不在回呼內操作裝置。miniaudio 的 output buffer 預填靜音，
        結尾／錯誤停止 yield，後續由 UI 回收裝置。
        """
        frames = yield b""
        remaining: int | None = None
        try:
            while True:
                requested = max(1, frames or FRAMES_PER_CHUNK)
                self._callback_requested_frames = requested
                try:
                    chunk = source.send(requested)
                except StopIteration:
                    break
                # A short decoder block must NOT be returned verbatim: miniaudio
                # zero-pads the native callback's unfilled frames *outside* the
                # DSP graph.  A delayed/convolved ending would then have a raw
                # silence gap between the source and its audible tail.
                expected_samples = requested * self._channels
                size = memoryview(chunk).nbytes // 4
                if size == expected_samples:
                    frames = yield self._process(chunk)
                    continue
                if size > expected_samples or size % self._channels:
                    raise ValueError("Decoder returned invalid PCM frame count")

                pieces = [chunk]
                source_frames = size // self._channels
                exhausted = not chunk
                while not exhausted and source_frames < requested:
                    try:
                        more = source.send(requested - source_frames)
                    except StopIteration:
                        exhausted = True
                        break
                    more_samples = memoryview(more).nbytes // 4
                    if more_samples > (requested - source_frames) * self._channels or (
                        more_samples % self._channels
                    ):
                        raise ValueError("Decoder returned invalid PCM frame count")
                    if more_samples == 0:
                        exhausted = True
                        break
                    pieces.append(more)
                    source_frames += more_samples // self._channels

                joined = (
                    np.zeros(expected_samples, dtype=np.float32)
                    if exhausted
                    else np.empty(expected_samples, dtype=np.float32)
                )
                offset = 0
                for piece in pieces:
                    decoded = np.frombuffer(piece, dtype=np.float32)
                    joined[offset : offset + decoded.size] = decoded
                    offset += decoded.size
                if exhausted:
                    # An EOF discovered in this request has no second opportunity
                    # to fill its unused native frames. Consume the graph tail in
                    # this same DSP invocation, but never count zero-padding as
                    # source PCM or as physical tail emitted beyond drain_frames.
                    drain = self.graph.drain_frames
                    credited_tail = min(requested - source_frames, drain)
                    remaining = drain - credited_tail
                    if source_frames == 0 and drain == 0:
                        break
                    frames = yield self._process(
                        joined,
                        source_frames=source_frames,
                        accounted_frames=source_frames + credited_tail,
                    )
                    break
                frames = yield self._process(joined)

            # 群延遲不等於尾音；在 EOF 捕捉完整的 drain 契約，
            # 最後一塊只送實際尾音長度，勿為 benchmark 增加靜音。
            if remaining is None:
                remaining = self.graph.drain_frames
            while remaining > 0:
                self._callback_requested_frames = max(1, frames or FRAMES_PER_CHUNK)
                count = min(remaining, self._callback_requested_frames)
                remaining -= count
                frames = yield self._process(bytes(count * self._channels * 4), source_pcm=False)
            self._on_end(generation)
        except Exception as exc:
            # 供給層失敗包含解碼／分析／格式錯誤等，不能誤報自然 EOF；
            # DSP stage 例外仍由 graph 的 transactional fallback 接住。
            self._mark_failed(f"{type(exc).__name__}: {exc}", generation)
        finally:
            with contextlib.suppress(miniaudio.MiniaudioError, OSError, ValueError):
                source.close()

    # ------------------------------------------------------------ 傳輸控制

    def play(self) -> bool:
        with self._lock:
            if self._path is None:
                return False
            if self.is_playing:
                return True
            if self._state in (TransportState.ENDED, TransportState.FAILED):
                target = 0.0 if self._state is TransportState.ENDED else self.position
                if not self._teardown_device() or not self._rebuild_stream(
                    int(target * self._sample_rate)
                ):
                    return False
            if self._callback is None:
                return False
            device = self._ensure_device()
            if device is None:
                self._mark_failed("Audio output device unavailable")
                return False
            # 某些 backend 會在 start() 尚未回傳前呼叫 callback；
            # 不可在 start 之後覆蓋同步發生的 ENDED/FAILED。
            self._state = TransportState.PLAYING
            try:
                device.start(self._callback)
            except (miniaudio.MiniaudioError, OSError) as exc:
                self._close_device()
                self._mark_failed(f"Audio device start failed: {exc}")
                return False
            return self._state is TransportState.PLAYING

    def pause(self) -> None:
        """停裝置但保留尚未耗盡的解碼器和 DSP state。"""
        with self._lock:
            if not self.is_playing or self._device is None:
                return
            try:
                self._device.stop()
            except (miniaudio.MiniaudioError, OSError) as exc:
                self._close_device()
                self._mark_failed(f"Audio device pause failed: {exc}")
                return
            if self.is_playing:
                self._state = TransportState.PAUSED

    def toggle(self) -> bool:
        if self.is_playing:
            self.pause()
        else:
            self.play()
        return self.is_playing

    def unload(self) -> bool:
        """解除媒體選擇，避免清空播放清單後再 seek 復活舊曲。"""
        with self._lock:
            if not self._teardown_device():
                return False
            self._path = None
            self._duration = 0.0
            self._set_position(0)
            self._state = TransportState.EMPTY
            self.graph.reset()
            self.analyzer.reset_track()
            return True

    def stop(self) -> None:
        self.unload()

    def seek(self, seconds: float) -> bool:
        """跳到指定秒數；拒絕非有限值，完整重建成功才回 True。"""
        with self._lock:
            if self._path is None or not math.isfinite(seconds):
                return False
            target = min(max(seconds, 0.0), self._duration) if self._duration else max(seconds, 0.0)
            was_playing = self.is_playing
            if not self._teardown_device():
                return False
            if not self._rebuild_stream(int(target * self._sample_rate)):
                return False
            return self.play() if was_playing else True

    def pump(self, frames: int = FRAMES_PER_CHUNK) -> int:
        """離線推進；不得與 native device 同時驅動 generator。"""
        with self._lock:
            if self.is_playing:
                return 0
            if self._callback is None or self._state in (
                TransportState.ENDED,
                TransportState.FAILED,
            ):
                return 0
            if frames <= 0:
                return 0
            before = self._frames_played
            try:
                self._callback.send(frames)
            except StopIteration:
                return 0
            return self._frames_played - before

    # ------------------------------------------------------------ 音訊回呼

    def _process(
        self,
        frame: Any,
        *,
        source_pcm: bool = True,
        source_frames: int | None = None,
        accounted_frames: int | None = None,
    ) -> bytes:
        """在音訊回呼執行緒上執行。只做 O(n) 的 numpy 運算。

        順序是 **Source Analyzer → DSP graph → User Volume**，而且這個順序
        是語意上的要求不是巧合：

        * 分析器拿到的必須是**未經任何處理**的訊號。音質量測要代表檔案本身，
          不能被 EQ 或音量旋鈕影響；視覺化也因此在小音量下依然有生氣。
        * 音量放最後。它是使用者的輸出旋鈕，不該進到任何量測或處理裡。

        graph 預設是空的，此時這裡與加入 graph 之前逐位元相同。
        """
        samples = np.frombuffer(frame, dtype=np.float32).copy()
        if samples.size == 0:
            return b""

        if samples.size % self._channels:
            raise ValueError("PCM block is not aligned to output channels")
        real_frames = (
            samples.size // self._channels
            if source_frames is None and source_pcm
            else (source_frames or 0)
        )
        if real_frames < 0 or real_frames * self._channels > samples.size:
            raise ValueError("Source frame count exceeds PCM block")
        if source_pcm and real_frames:
            source_samples = samples[: real_frames * self._channels]
            # 不把 NaN/Inf 送進分析器、DSP 或音訊裝置；一個壞樣本不能污染
            # 整首歌的統計與濾波器歷史。有限樣本保持原有位元。
            for start in range(0, source_samples.size, self._finite_mask.size):
                view = source_samples[start : start + self._finite_mask.size]
                mask = self._finite_mask[: view.size]
                np.isfinite(view, out=mask)
                np.logical_not(mask, out=mask)
                self._invalid_samples += int(np.count_nonzero(mask))
                np.copyto(view, np.float32(0), where=mask)
            self.analyzer.push_interleaved(source_samples)
            self._source_frames += real_frames

        credited_frames = (
            samples.size // self._channels if accounted_frames is None else accounted_frames
        )
        if credited_frames < real_frames or credited_frames > samples.size // self._channels:
            raise ValueError("Accounted frame count exceeds PCM block")
        self._frames_played += credited_frames

        # graph.process 保證不拋例外：任何一級出錯就整條永久降級，
        # 這一次的 samples 原樣通過。回呼絕不能因為 DSP 出錯而死掉。
        self.graph.process(samples)
        heard = self._frames_played - self.graph.committed_latency_frames
        self._heard_frames = min(
            self._source_frames, max(self._heard_frames, self._seek_origin, heard)
        )

        self._gain_ramp(samples, self._target_gain)
        return samples.tobytes()

    def _prepare_gain_ramp_buffer(self) -> None:
        """在主執行緒預配音量斜坡，回呼只重用這段 frame-gain 工作區。"""
        self._gain_ramp_buffer = np.empty(
            max(VOLUME_RAMP_FRAMES, self._max_callback_frames()), dtype=np.float32
        )

    def _reset_volume_ramp(self) -> None:
        """新串流從當前目標音量開始；暫停／續播不呼叫此方法。"""
        target = self._target_gain
        self._volume_initialized = False
        self._applied_volume = target
        self._gain_target = target
        self._gain_ramp_remaining = 0
        self._gain_ramp_step = 0.0

    def _gain_ramp(self, samples: FloatArray, target: float) -> None:
        """以每音框共用的增益平滑過渡；短 callback 會延續未完成的斜坡。"""
        if not self._volume_initialized:
            self._volume_initialized = True
            self._applied_volume = target
            self._gain_target = target
            self._gain_ramp_remaining = 0
            self._gain_ramp_step = 0.0
            if target != 1.0:
                samples *= target
            return

        if target != self._gain_target:
            self._gain_target = target
            if target == self._applied_volume:
                self._gain_ramp_remaining = 0
                self._gain_ramp_step = 0.0
            else:
                self._gain_ramp_remaining = VOLUME_RAMP_FRAMES
                self._gain_ramp_step = (target - self._applied_volume) / VOLUME_RAMP_FRAMES

        frames = samples.size // self._channels
        if frames == 0:
            return

        if self._gain_ramp_remaining == 0:
            if self._applied_volume != 1.0:
                samples *= self._applied_volume
            return

        ramp_frames = min(frames, self._gain_ramp_remaining)
        frame_samples = samples.reshape(-1, self._channels)
        ramp = self._gain_ramp_buffer[:ramp_frames]
        np.multiply(
            self._gain_ramp_indices[:ramp_frames],
            np.float32(self._gain_ramp_step),
            out=ramp,
        )
        np.add(ramp, np.float32(self._applied_volume), out=ramp)
        completes_ramp = ramp_frames == self._gain_ramp_remaining
        if completes_ramp:
            ramp[-1] = np.float32(self._gain_target)
        frame_samples[:ramp_frames] *= ramp[:, np.newaxis]
        self._applied_volume = float(ramp[-1])
        self._gain_ramp_remaining -= ramp_frames

        if completes_ramp:
            self._applied_volume = self._gain_target
            self._gain_ramp_step = 0.0
        if frames > ramp_frames:
            frame_samples[ramp_frames:] *= self._gain_target

    def _on_end(self, generation: int) -> None:
        """只有目前串流可發布自然 EOF；不要從 native callback 停裝置。"""
        if generation == self._generation:
            self._heard_frames = self._source_frames
            self._finished = generation
            self._state = TransportState.ENDED

    # ------------------------------------------------------------ 清理

    def close(self) -> None:
        self.unload()

    def __enter__(self) -> AudioEngine:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()


def _probe_duration(path: str) -> float:
    """沒有標籤資訊時的時長退路。

    ``get_file_info`` 對部分容器（實測 OGG）在非 ASCII 路徑上會失敗，
    所以查不到就回 0，讓 UI 顯示「--:--」而不是崩潰。
    """
    try:
        duration = float(miniaudio.get_file_info(path).duration)
        return duration if math.isfinite(duration) and duration >= 0 else 0.0
    except (miniaudio.MiniaudioError, OSError, AttributeError):
        return 0.0


def decode_all(path: str, sample_rate: int, channels: int = 2) -> FloatArray:
    """把整個檔案解碼成交錯的 float32。

    離線分析用（例如一次算完整首的波形）。同樣走 ``stream_file``，
    因為 ``decode_file`` 不支援非 ASCII 路徑。
    """
    try:
        source = miniaudio.stream_file(
            path,
            output_format=miniaudio.SampleFormat.FLOAT32,
            nchannels=channels,
            sample_rate=sample_rate,
            frames_to_read=4096,
        )
        # stream_file 已 primed；next() 會消耗第一批 PCM。
    except (miniaudio.MiniaudioError, OSError, FileNotFoundError):
        return np.zeros(0, dtype=np.float32)

    collected = array.array("f")
    while True:
        try:
            chunk = source.send(4096)
        except StopIteration:
            break
        if not len(chunk):
            break
        collected.extend(chunk)
    return np.frombuffer(collected, dtype=np.float32)
