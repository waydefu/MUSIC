"""音訊傳輸狀態與供給錯誤：故障不必開實體音效卡即可重現。"""

from __future__ import annotations

import array
import contextlib
import inspect
import wave
from pathlib import Path
from typing import Any

import miniaudio
import numpy as np
import pytest

from aurora.audio.engine import AudioEngine, TransportState


def _pcm_file(path: Path, frames: int = 320, rate: int = 48000) -> Path:
    with wave.open(str(path), "wb") as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes(array.array("h", [1200, -1200] * frames).tobytes())
    return path


class FakeDevice:
    def __init__(self, *, callback_on_start: bool = False, fail_start: bool = False) -> None:
        self.starts = 0
        self.stops = 0
        self.closes = 0
        self.callback_on_start = callback_on_start
        self.fail_start = fail_start

    def start(self, callback: Any) -> None:
        self.starts += 1
        if self.fail_start:
            raise miniaudio.MiniaudioError("forced start fail")
        if self.callback_on_start:
            with contextlib.suppress(StopIteration):
                callback.send(1024)

    def stop(self) -> None:
        self.stops += 1

    def close(self) -> None:
        self.closes += 1


def test_unload_removes_old_media_and_disables_old_seek(tmp_path: Path) -> None:
    path = _pcm_file(tmp_path / "一.wav")
    engine = AudioEngine(48000)
    assert engine.load(str(path))
    assert engine.pump(128) == 128
    assert engine.unload()
    assert engine.state is TransportState.EMPTY
    assert engine.path is None
    assert engine.duration == 0
    assert engine.position == 0
    assert engine.pump(128) == 0
    assert not engine.seek(0)
    assert not engine.play()


def test_replay_after_eof_reprimes_not_exhausted_callback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _pcm_file(tmp_path / "一.wav")
    engine = AudioEngine(48000)
    assert engine.load(str(path))
    assert engine.pump(1024) == 320
    assert engine.pump(1024) == 0
    assert engine.state is TransportState.ENDED
    assert engine.take_finished()
    old_callback = engine._callback
    assert inspect.getgeneratorstate(old_callback) == inspect.GEN_CLOSED

    stale = FakeDevice()
    fresh = FakeDevice(callback_on_start=True)
    engine._device = stale  # type: ignore[assignment]
    monkeypatch.setattr(engine, "_ensure_device", lambda: fresh)
    assert engine.play()
    assert engine.is_playing
    assert engine._callback is not old_callback
    assert stale.closes == 1  # 同步 replay 清空舊 device，不能留下 zombie
    assert fresh.starts == 1
    engine.close()


def test_finished_consumption_is_one_shot_and_replay_not_old_event(tmp_path: Path) -> None:
    engine = AudioEngine(48000)
    assert engine.load(str(_pcm_file(tmp_path / "a.wav")))
    while engine.pump(1024):
        pass
    assert engine.take_finished()
    assert not engine.take_finished()
    assert engine.seek(0.0)
    assert not engine.take_finished()
    assert engine.state is TransportState.LOADED


def test_load_failure_clears_path_but_publishes_error(tmp_path: Path) -> None:
    engine = AudioEngine(48000)
    assert not engine.load(str(tmp_path / "missing.wav"))
    assert engine.path is None
    assert engine.state is TransportState.FAILED
    assert "decoding" in (engine.take_transport_error() or "")
    assert engine.take_transport_error() is None


def test_rate_change_decoder_reopen_failure_is_not_reported_as_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = _pcm_file(tmp_path / "vanished.wav")
    engine = AudioEngine(48000)
    assert engine.load(str(path))
    # Windows 會鎖住仍被解碼器開啟的檔案，不能用 unlink 模擬「重開失敗」；
    # 在真正的重新開啟邊界注入 I/O 故障，各平台驗證的是同一個狀態契約。
    def cannot_reopen(*args: object, **kwargs: object) -> None:
        raise miniaudio.MiniaudioError("source disappeared before reopen")

    monkeypatch.setattr(miniaudio, "stream_file", cannot_reopen)
    assert not engine.configure_output(44100)
    assert engine.sample_rate == 48000
    assert engine.state is TransportState.FAILED
    assert engine._callback is None
    assert "format" in (engine.take_transport_error() or "")


def test_failed_device_start_recovers_after_new_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = AudioEngine(48000)
    assert engine.load(str(_pcm_file(tmp_path / "a.wav")))
    failure = FakeDevice(fail_start=True)
    engine._device = failure  # type: ignore[assignment]
    assert not engine.play()
    assert not engine.is_playing
    assert failure.closes == 1
    assert "start" in (engine.take_transport_error() or "")
    recovery = FakeDevice()
    monkeypatch.setattr(engine, "_ensure_device", lambda: recovery)
    assert engine.play()
    assert engine.is_playing
    engine.close()


def test_close_failure_keeps_media_selection_and_prevents_unsafe_unload(
    tmp_path: Path,
) -> None:
    engine = AudioEngine(48000)
    path = _pcm_file(tmp_path / "active.wav")
    assert engine.load(str(path))
    previous = engine._callback

    class Uncloseable(FakeDevice):
        def close(self) -> None:
            raise miniaudio.MiniaudioError("device still active")

    engine._device = Uncloseable()  # type: ignore[assignment]
    assert not engine.unload()
    assert engine.path == str(path)
    assert engine._callback is previous
    assert engine.state is TransportState.FAILED
    assert engine.take_transport_error() == "Audio device close failed: device still active"
    assert engine._callback is previous
    # Simulate external driver release and allow the caller to retry cleanly.
    engine._device = FakeDevice()  # type: ignore[assignment]
    assert engine.unload()
    assert engine.state is TransportState.EMPTY


def test_failed_device_restart_rolls_back_format_and_publishes_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = AudioEngine(48000)
    assert engine.load(str(_pcm_file(tmp_path / "a.wav", frames=2048)))
    engine._state = TransportState.PLAYING
    previous_rate = engine.sample_rate
    broken = FakeDevice(fail_start=True)
    monkeypatch.setattr(engine, "_ensure_device", lambda: broken)
    assert not engine.configure_output(44100)
    assert engine.sample_rate == previous_rate
    assert engine.state is TransportState.FAILED
    assert engine.path is not None
    assert engine._callback is None
    assert "format" in (engine.take_transport_error() or "")


def test_seek_refuses_nonfinite_without_mutating_state(tmp_path: Path) -> None:
    engine = AudioEngine(48000)
    assert engine.load(str(_pcm_file(tmp_path / "a.wav")))
    before = (engine.position, engine.path, engine.state)
    for value in [float("nan"), float("inf"), -float("inf")]:
        assert not engine.seek(value)
        assert (engine.position, engine.path, engine.state) == before


def test_midstream_decode_failure_not_a_natural_end() -> None:
    engine = AudioEngine(48000)

    def bad() -> Any:
        frames = yield array.array("f")
        yield array.array("f", [0.2, 0.2] * frames)
        raise miniaudio.DecodeError("injected decode fail")

    source = bad()
    next(source)
    callback = engine._stream_callback(source, engine._generation)
    next(callback)
    engine._callback = callback
    engine._path = "injected"
    engine._state = TransportState.LOADED
    assert engine.pump(32) == 32
    assert engine.pump(32) == 0
    assert engine.state is TransportState.FAILED
    assert not engine.take_finished()
    assert engine.take_transport_error() == "DecodeError: injected decode fail"


def test_nonfinite_pcm_is_sanitized_before_analyzer_and_graph() -> None:
    engine = AudioEngine(48000)
    samples = np.array(
        [1.0, float("nan"), float("inf"), -float("inf"), 0.2, -0.4], dtype=np.float32
    )
    got = np.frombuffer(engine._process(samples.tobytes()), dtype=np.float32)
    np.testing.assert_array_equal(got, np.array([1.0, 0.0, 0.0, 0.0, 0.2, -0.4], dtype=np.float32))
    assert engine.invalid_samples == 3
    assert np.isfinite(engine.analyzer._ring.latest(6)).all()
    assert engine.state is TransportState.EMPTY


def test_large_pcm_at_high_output_rate_uses_decoder_capacity(tmp_path: Path) -> None:
    engine = AudioEngine(384000)
    assert engine.load(str(_pcm_file(tmp_path / "384k.wav", frames=48000)))
    # 384k × 60ms=23040，高於 pyminiaudio 預設 decoder 的 16384。
    assert engine.pump(23040) == 23040
    assert engine.state is TransportState.LOADED
    assert engine.take_transport_error() is None


def test_source_analyzer_does_not_consume_dsp_drain_silence(tmp_path: Path) -> None:
    class Delay:
        def __init__(self, length: int) -> None:
            self._frames = length
            self._memory = np.empty(0, dtype=np.float32)

        def prepare(self, sample_rate: int, channels: int, max_frames: int) -> None:
            self._memory = np.zeros(self._frames * channels, dtype=np.float32)

        def process(self, buf: np.ndarray) -> None:
            tmp = np.concatenate((self._memory, buf))
            buf[:] = tmp[: len(buf)]
            self._memory[:] = tmp[len(buf) :]

        def reset(self) -> None:
            self._memory.fill(0)

        @property
        def latency_frames(self) -> int:
            return self._frames

    engine = AudioEngine(48000)
    engine.graph.set_stages((Delay(72),))  # type: ignore[arg-type]
    assert engine.load(str(_pcm_file(tmp_path / "tail.wav", frames=320)))
    total = 0
    while (advanced := engine.pump(128)) > 0:
        total += advanced
    assert total == 320 + 72
    assert engine._source_frames == 320
    assert engine.position == pytest.approx(320 / 48000)
    assert engine.analyzer._ring.written == 320 * 2  # 現在 ring 存立體聲樣本
    assert engine.take_finished()
    assert engine._callback is not None


def test_partial_last_source_fills_native_request_with_seamless_dsp_tail(tmp_path: Path) -> None:
    """An undersized decoder result must not create a raw native silence gap."""

    class Delay:
        def __init__(self, length: int) -> None:
            self.length = length
            self.memory = np.empty(0, dtype=np.float32)

        def prepare(self, sample_rate: int, channels: int, max_frames: int) -> None:
            self.memory = np.zeros(self.length * channels, dtype=np.float32)

        def process(self, buf: np.ndarray) -> None:
            combined = np.concatenate((self.memory, buf))
            buf[:] = combined[: len(buf)]
            self.memory[:] = combined[len(buf) :]

        def reset(self) -> None:
            self.memory.fill(0)

        @property
        def latency_frames(self) -> int:
            return self.length

    engine = AudioEngine(48000)
    engine.graph.set_stages((Delay(72),))  # type: ignore[arg-type]
    assert engine.load(str(_pcm_file(tmp_path / "short.wav", frames=320)))
    assert engine._callback is not None
    # pyminiaudio asks for 1024 frames: original implementation returned only
    # 320, so the native layer inserted 704 dry zeros BEFORE the DSP drain.
    rendered = np.frombuffer(engine._callback.send(1024), dtype=np.float32).reshape(-1, 2)
    assert rendered.shape == (1024, 2)
    expected = np.tile(np.array([1200, -1200], dtype=np.float32) / 32768, (320, 1))
    np.testing.assert_allclose(rendered[:72], 0, atol=1e-7)
    np.testing.assert_allclose(rendered[72:392], expected, atol=1e-7)
    np.testing.assert_allclose(rendered[392:], 0, atol=1e-7)
    assert engine._source_frames == 320
    assert engine._frames_played == 392
    assert engine.analyzer._ring.written == 320 * 2
    with pytest.raises(StopIteration):
        engine._callback.send(1024)
    assert engine.state is TransportState.ENDED


def test_fragmented_decoder_blocks_are_merged_to_one_native_request() -> None:
    engine = AudioEngine(48000)

    def fragmented() -> Any:
        _ = yield array.array("f")
        _ = yield array.array("f", [0.25, -0.25] * 80)
        _ = yield array.array("f", [0.5, -0.5] * 40)

    source = fragmented()
    next(source)
    callback = engine._stream_callback(source, engine._generation)
    next(callback)
    output = np.frombuffer(callback.send(256), dtype=np.float32).reshape(-1, 2)
    assert output.shape == (256, 2)
    np.testing.assert_allclose(output[:80, 0], 0.25)
    np.testing.assert_allclose(output[80:120, 0], 0.5)
    np.testing.assert_allclose(output[120:], 0)
    assert engine._source_frames == 120
    assert engine._frames_played == 120
    with pytest.raises(StopIteration):
        callback.send(256)


def test_misaligned_decoder_block_causes_failure_not_false_natural_eof() -> None:
    engine = AudioEngine(48000)

    def invalid() -> Any:
        _ = yield array.array("f")
        yield array.array("f", [0.5] * 7)  # stereo frame count must be integral

    source = invalid()
    next(source)
    callback = engine._stream_callback(source, engine._generation)
    next(callback)
    with pytest.raises(StopIteration):
        callback.send(8)
    assert engine.state is TransportState.FAILED
    assert not engine.take_finished()
    assert "Decoder returned invalid PCM frame count" in (engine.take_transport_error() or "")
