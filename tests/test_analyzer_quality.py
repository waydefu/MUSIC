"""獨立 negative controls：品質資料不應因 callback 爭鎖／相位／單一長連段被誤導。"""

from __future__ import annotations

import threading
import time

import numpy as np
import pytest

from aurora.audio.analyzer import Analyzer, RingBuffer
from aurora.core.abcompare import compare
from aurora.core.constants import ANALYSIS_FFT_SIZE, ROLLOFF_MIN_FRAMES
from aurora.core.dsp import LevelMeter, RolloffAnalyzer, classify_rolloff
from aurora.core.models import (
    AudioFormat,
    CodecInfo,
    Confidence,
    EndpointInfo,
    Track,
    TransportKind,
)
from aurora.core.quality import build_report

RATE = 44100


def test_antiphase_stereo_high_frequency_survives_quality_analysis() -> None:
    frames = ROLLOFF_MIN_FRAMES * ANALYSIS_FFT_SIZE
    t = np.arange(frames, dtype=np.float64) / RATE
    front = 0.1 * np.sin(2 * np.pi * 440 * t)
    high = 0.15 * np.sin(2 * np.pi * 21300 * t)
    stereo = np.column_stack((front + high, front - high)).astype(np.float32)
    analyzer = RolloffAnalyzer(RATE, channels=2)
    for block in np.array_split(stereo, 64):
        analyzer.feed(block.reshape(-1))
    result = analyzer.result(lossless_container=True, source_sample_rate=RATE)
    assert result.enough_data
    assert result.cutoff_hz is not None and result.cutoff_hz > 21000
    assert not result.suspected_transcode
    assert result.estimated_kbps is None


def test_native_lossless_lowpassed_signal_is_not_called_transcoded() -> None:
    sample = classify_rolloff(500.0, lossless_container=True, source_sample_rate=RATE)
    assert sample.enough_data
    assert sample.cutoff_hz == 500.0
    assert not sample.suspected_transcode
    assert sample.estimated_kbps is None
    assert "非編碼證明" in sample.label


def test_prolonged_overrange_is_flagged_despite_only_one_clipping_event() -> None:
    meter = LevelMeter()
    for _ in range(10):
        meter.feed(np.full(48000, 1.25, dtype=np.float32))
    stats = meter.stats()
    assert stats.clipped_runs == 1
    assert stats.hot_frames == 480000
    assert stats.longest_clipped_run == 480000
    assert stats.overrange_samples == 480000
    fmt = AudioFormat(48000, 2, 32, is_float=True)
    report = build_report(
        track=Track(path="x.wav", title="x", fmt=fmt, codec="wav", lossless=True),
        engine_format=fmt,
        endpoint=EndpointInfo(
            id="wired", friendly_name="wired", description="", enumerator="test",
            instance_id="wired", transport=TransportKind.WIRED, device_format=fmt,
        ),
        codec=CodecInfo("PCM", Confidence.MEASURED),
        rolloff=classify_rolloff(20000, lossless_container=True, source_sample_rate=48000),
        levels=stats,
    )
    assert report.stars < 5
    assert any("超過" in warning for warning in report.warnings)
    assert any("480000" in warning for warning in report.warnings)


def test_level_meter_continuation_tracks_longest_run_without_double_count() -> None:
    meter = LevelMeter()
    meter.feed(np.ones(1024, dtype=np.float32))
    meter.feed(np.ones(1024, dtype=np.float32))
    assert meter.stats().clipped_runs == 1
    assert meter.stats().longest_clipped_run == 2048
    meter.discontinue()
    meter.feed(np.ones(512, dtype=np.float32))
    assert meter.stats().clipped_runs == 2
    assert meter.stats().longest_clipped_run == 2048


@pytest.mark.parametrize("kind", ("missing", "zero_reference", "both_zero"))
def test_ab_comparison_rejects_insufficient_or_silent_as_matched(kind: str) -> None:
    signal = np.tile(np.array([0.25, -0.25], dtype=np.float32), 1024)
    if kind == "missing":
        result = compare(signal, signal, latency_frames=9999, channels=2)
    elif kind == "zero_reference":
        result = compare(np.zeros_like(signal), signal, latency_frames=0, channels=2)
    else:
        result = compare(np.zeros_like(signal), np.zeros_like(signal),
                         latency_frames=0, channels=2)
    assert not result.level_matched
    assert np.isnan(result.rms_delta_db)


def test_callback_writer_never_waits_for_analysis_snapshot_lock() -> None:
    ring = RingBuffer(16)
    ring.write(np.arange(8, dtype=np.float32))
    held = threading.Event()
    release = threading.Event()

    def hold_lock() -> None:
        with ring._lock:
            held.set()
            assert release.wait(timeout=2)

    reader = threading.Thread(target=hold_lock)
    reader.start()
    assert held.wait(timeout=2)
    samples = np.array([8.0, 9.0, 10.0], dtype=np.float32)
    elapsed = []
    try:
        def emit() -> None:
            started = time.perf_counter()
            ring.write(samples)
            elapsed.append(time.perf_counter() - started)
        writer = threading.Thread(target=emit)
        writer.start()
        writer.join(timeout=0.05)
        assert not writer.is_alive(), "音訊回呼不能等待持鎖 UI"
        assert elapsed[0] < 0.05
    finally:
        release.set()
        reader.join(timeout=2)
    assert ring.pending_dropped == 3
    ring.write(np.array([11.0, 12.0], dtype=np.float32))
    fresh, cursor, missed, _ = ring.snapshot(8, 16)
    assert cursor == 13
    assert missed == 3
    np.testing.assert_array_equal(fresh, [11.0, 12.0])


def test_analyzer_uses_a_single_multichannel_window_and_reports_drop() -> None:
    analyzer = Analyzer(48000, 2)
    block = np.full((2048, 2), 0.25, dtype=np.float32)
    analyzer.push_interleaved(block.reshape(-1))
    analyzer.tick(0.016)
    assert analyzer.levels().total_frames == 2048
    assert analyzer.levels().missed_frames == 0
    analyzer._ring._lock.acquire()
    try:
        analyzer.push_interleaved(block.reshape(-1))
    finally:
        analyzer._ring._lock.release()
    analyzer.push_interleaved(block.reshape(-1))
    analyzer.tick(0.016)
    assert analyzer.levels().missed_frames == 2048
    # 缺口前後訊號不能被當成無縫 RMS 或 clipping 連段。
    assert analyzer.levels().total_frames == 4096
