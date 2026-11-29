"""Independent boundary oracles for the production DSP pipeline.

Unlike partition-invariance tests, these expected values come from analytical
impulses, WAV format tags and explicit state transitions, not a second render
through the same implementation.
"""

from __future__ import annotations

import struct
import sys
import wave
from pathlib import Path

import numpy as np
import pytest

from aurora.core.constants import EQ_BAND_HZ
from aurora.core.dsp_graph import DspGraph
from aurora.core.eq import GraphicEqualizer, design_kernel
from aurora.core.hrtf import _resample, load_filters
from aurora.core.reflections import EarlyReflections, _bandpass_kernel
from aurora.core.spatial import SpatialUpmix

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import import_hrtf

RATE = 48_000
CHANNELS = 2
BLOCK = 512


def _feed(processor: object, audio: np.ndarray, block: int = BLOCK) -> np.ndarray:
    output = audio.astype(np.float32, copy=True).reshape(-1)
    for start in range(0, output.size, block * CHANNELS):
        processor.process(output[start : start + block * CHANNELS])  # type: ignore[attr-defined]
    return output.reshape(-1, CHANNELS)


@pytest.mark.parametrize("source_at", [0, 1, 511, 512, 1023, 2048, 8200])
def test_spatial_neutral_exactly_preserves_boundary_impulse(source_at: int) -> None:
    """The initial sample cannot disappear behind the first Hann endpoint."""
    node = SpatialUpmix()
    node.prepare(RATE, CHANNELS, BLOCK)
    node.amount = 1.0
    node.surround_level = 0.0
    node.depth_db = 0.0
    node.width = 1.0
    assert node.latency_frames > 0

    source = np.zeros((source_at + 1, CHANNELS), dtype=np.float32)
    source[source_at, 0] = 0.5
    padded = np.concatenate((source, np.zeros((node.latency_frames + node.tail_frames, 2))))
    output = _feed(node, padded)
    expected = np.zeros_like(output)
    expected[source_at + node.latency_frames, 0] = 0.5
    np.testing.assert_allclose(output, expected, atol=1e-7, rtol=0)


def test_eq_graph_drain_matches_independent_fir_convolution() -> None:
    """At EOF, last convolution tap must be emitted even after group latency."""
    node = GraphicEqualizer(taps=127)
    gains = [0.0] * len(EQ_BAND_HZ)
    gains[6] = -8.0
    node.set_gains(gains)
    graph = DspGraph()
    graph.set_stages((node,))
    graph.prepare(RATE, CHANNELS, 64)
    assert graph.latency_frames == 63
    assert graph.tail_frames == 63
    assert graph.drain_frames == 126

    original = np.zeros((65, CHANNELS), dtype=np.float32)
    original[-1, 0] = 0.75
    full = np.concatenate((original, np.zeros((graph.drain_frames, CHANNELS)))).astype(np.float32)
    actual = _feed(graph, full, block=64)
    oracle = np.convolve(original[:, 0].astype(np.float64), design_kernel(gains, RATE, 127))
    np.testing.assert_allclose(actual[:, 0], oracle, rtol=0, atol=2e-7)
    np.testing.assert_array_equal(actual[:, 1], 0)
    assert abs(float(actual[-1, 0])) > 1e-12


def test_graph_reset_republishes_eq_generation_before_next_track() -> None:
    """An old EQ snapshot must not replay convolution tail across seek/reset."""
    node = GraphicEqualizer(taps=127)
    graph = DspGraph()
    graph.set_stages((node,))
    graph.set_snapshot_processors((node,))
    graph.prepare(RATE, CHANNELS, 64)
    gains = [0.0] * len(EQ_BAND_HZ)
    gains[6] = -8.0
    node.set_gains(gains)
    graph.publish_controls()

    old = np.zeros((64, 2), dtype=np.float32)
    old[-1, 0] = 0.75
    _feed(graph, old, block=64)
    assert node._tail is not None
    assert np.max(np.abs(node._tail)) > 1e-4

    graph.reset()  # transport has already stopped its callback
    fresh = _feed(graph, np.zeros((256, 2), dtype=np.float32), block=64)
    np.testing.assert_array_equal(fresh, 0)
    assert not graph.degraded


def test_eq_snapshot_hard_bypass_reentry_clears_tail_without_republishing() -> None:
    """The callback cannot refresh UI snapshots, but may clear its own FIR tail."""
    eq = GraphicEqualizer(taps=127)
    graph = DspGraph()
    graph.set_stages((eq,))
    graph.set_snapshot_processors((eq,))
    graph.prepare(RATE, 2, 64)
    gains = [0.0] * len(EQ_BAND_HZ)
    gains[6] = -8.0
    eq.set_gains(gains)
    graph.publish_controls()

    old = np.zeros((64, 2), dtype=np.float32)
    old[-1, 0] = 0.75
    _feed(graph, old, block=64)
    assert eq._tail is not None and np.max(np.abs(eq._tail)) > 1e-4
    graph.bypass = True
    bypassed = np.zeros((64, 2), dtype=np.float32)
    bypassed[0, 1] = 0.125
    np.testing.assert_array_equal(_feed(graph, bypassed, block=64), bypassed)
    graph.bypass = False
    restored = _feed(graph, np.zeros((256, 2), dtype=np.float32), block=64)
    np.testing.assert_array_equal(restored, 0)
    assert not graph.degraded


def test_graph_hard_bypass_reentry_flushes_dormant_history() -> None:
    """Old overlap must not replay after a long hard-bypassed gap."""
    node = SpatialUpmix()
    node.prepare(RATE, CHANNELS, BLOCK)
    node.amount = 1.0
    node.surround_level = 0.0
    node.depth_db = 0.0
    node.width = 1.0
    graph = DspGraph()
    graph.set_stages((node,))
    graph.prepare(RATE, CHANNELS, BLOCK)
    source = np.zeros((BLOCK, CHANNELS), dtype=np.float32)
    source[0, 0] = 0.5
    _feed(graph, source)
    graph.bypass = True
    assert graph.latency_frames == graph.drain_frames == 0
    for _ in range(20):
        bypassed = np.zeros_like(source)
        bypassed[0, 0] = 0.01
        np.testing.assert_array_equal(_feed(graph, bypassed), bypassed)
    graph.bypass = False
    fresh = _feed(graph, np.zeros((BLOCK * 6, CHANNELS), dtype=np.float32))
    np.testing.assert_array_equal(fresh, 0)
    assert graph.committed_latency_frames == node.latency_frames


def test_registered_latency_and_tail_share_a_control_publication() -> None:
    """A slider mutation must not change reported latency before its block does."""
    spatial = SpatialUpmix()
    graph = DspGraph()
    graph.set_stages((spatial,))
    graph.set_snapshot_processors((spatial,))
    graph.prepare(RATE, CHANNELS, BLOCK)
    assert graph.latency_frames == graph.drain_frames == 0

    spatial.amount = 1.0
    # UI is still assembling a linked update; callback has the *old* amount.
    assert graph.latency_frames == graph.drain_frames == 0
    graph.publish_controls()
    latency = spatial.latency_frames
    tail = spatial.tail_frames
    assert graph.latency_frames == latency
    assert graph.drain_frames == latency + tail

    spatial.amount = 0.0
    assert graph.latency_frames == latency
    graph.process(np.zeros(BLOCK * 2, dtype=np.float32))
    assert graph.committed_latency_frames == latency
    graph.publish_controls()
    assert graph.latency_frames == graph.tail_frames == graph.drain_frames == 0


def test_reflections_renderer_toggle_discards_inactive_fir_tail() -> None:
    """Re-enabling old renderer cannot emit a frozen ancient reflection."""
    node = EarlyReflections()
    node.amount = 1.0
    node.prepare(RATE, CHANNELS, 128)
    node.binaural = True
    # Seed a real impulse that reaches the binaural FIR and leaves its tail.
    impulse = np.zeros((1408, CHANNELS), dtype=np.float32)
    impulse[0] = 0.5
    _feed(node, impulse, block=128)
    assert node._binaural_tail is not None
    assert float(np.max(np.abs(node._binaural_tail))) > 1e-10
    node.binaural = False
    _feed(node, np.zeros((BLOCK * 20, CHANNELS)), block=128)
    node.binaural = True
    observed = _feed(node, np.zeros((BLOCK * 4, CHANNELS)), block=128)
    np.testing.assert_array_equal(observed, 0)


def test_graph_rejects_nonfinite_stage_output_without_partial_commit() -> None:
    class CorruptStage:
        @property
        def latency_frames(self) -> int:
            return 0
        def prepare(self, *_args: int) -> None:
            pass
        def reset(self) -> None:
            pass
        def process(self, buf: np.ndarray) -> None:
            buf[1] = np.nan

    graph = DspGraph()
    graph.set_stages((CorruptStage(),))
    graph.prepare(RATE, CHANNELS, BLOCK)
    original = np.array([0.5, -0.25, 0.1, 0.25], dtype=np.float32)
    signal = original.copy()
    graph.process(signal)
    np.testing.assert_array_equal(signal, original)
    assert graph.degraded
    assert "non-finite" in (graph.degradation_reason or "")


def test_eq_unrepresentable_boost_requires_no_headroom_or_dsp() -> None:
    gains = [0.0] * len(EQ_BAND_HZ)
    gains[-1] = 12.0  # 16 kHz band is impossible on a 16 kHz output.
    node = GraphicEqualizer()
    node.set_gains(gains)
    assert node.is_flat_at(16_000)
    assert node.headroom_db_at(16_000) == 0
    node.prepare(16_000, CHANNELS, BLOCK)
    assert node.is_flat
    assert node.latency_frames == node.tail_frames == 0
    kernel = design_kernel(gains, 16_000)
    np.testing.assert_allclose(kernel, np.eye(1, kernel.size, kernel.size // 2)[0], atol=1e-12)


def test_low_rate_reflection_bandpass_cannot_alias_above_nyquist() -> None:
    kernel = _bandpass_kernel(257, 8000, 300, 12000)
    assert np.isfinite(kernel).all()
    assert abs(float(kernel.sum())) < 0.02  # DC attenuated by the high pass.
    assert np.max(np.abs(np.fft.rfft(kernel, n=16384))) < 1.2


@pytest.mark.parametrize("src,dest,wave_bin", [(8, 12, 4), (12, 8, 4)])
def test_hrtf_fourier_resampler_preserves_nyquist_bin(src: int, dest: int, wave_bin: int) -> None:
    x = np.cos(2 * np.pi * wave_bin * np.arange(src) / src)
    result = _resample(x, src, dest)
    expected = src / dest * np.cos(2 * np.pi * wave_bin * np.arange(dest) / dest)
    np.testing.assert_allclose(result, expected, rtol=0, atol=1e-12)


def test_measured_hrtf_rejects_silent_far_ear_direction(tmp_path: Path) -> None:
    taps = 64
    near = np.zeros((3, taps))
    far = np.zeros_like(near)
    near[:, 8] = 0.8
    far[:, 12] = 0.4
    far[2] = 0.0
    path = tmp_path / "silent-direction.npz"
    np.savez(path, sample_rate=RATE, azimuths=[0, 30, 110], ipsi=near, contra=far)
    assert load_filters(RATE, 1024, path) is None


def test_hrtf_importer_distinguishes_32bit_pcm_from_ieee_float(tmp_path: Path) -> None:
    pcm = np.array([[-2**31, 2**30], [2**31 - 1, -(2**30)]], dtype="<i4")
    pcm_path = tmp_path / "pcm32.wav"
    with wave.open(str(pcm_path), "wb") as handle:
        handle.setnchannels(2)
        handle.setframerate(RATE)
        handle.setsampwidth(4)
        handle.writeframes(pcm.tobytes())
    _, left, right = import_hrtf.read_stereo_wav(pcm_path)
    np.testing.assert_allclose(left, [-1.0, 1.0 - 1 / (2**31)], atol=1e-10)
    np.testing.assert_allclose(right, [0.5, -0.5], atol=1e-10)

    floats = np.array([[0.75, -0.25], [0.125, 0.5]], dtype="<f4")
    payload = struct.pack("<HHIIHH", 3, 2, RATE, RATE * 8, 8, 32)
    chunks = b"fmt " + struct.pack("<I", len(payload)) + payload
    chunks += b"data" + struct.pack("<I", floats.nbytes) + floats.tobytes()
    float_path = tmp_path / "float32.wav"
    float_path.write_bytes(b"RIFF" + struct.pack("<I", 4 + len(chunks)) + b"WAVE" + chunks)
    _, left, right = import_hrtf.read_stereo_wav(float_path)
    np.testing.assert_allclose(left, floats[:, 0])
    np.testing.assert_allclose(right, floats[:, 1])

    floats[0, 0] = np.nan
    broken = tmp_path / "nonfinite.wav"
    chunks = b"fmt " + struct.pack("<I", len(payload)) + payload
    chunks += b"data" + struct.pack("<I", floats.nbytes) + floats.tobytes()
    broken.write_bytes(b"RIFF" + struct.pack("<I", 4 + len(chunks)) + b"WAVE" + chunks)
    with pytest.raises(ValueError, match="非有限"):
        import_hrtf.read_stereo_wav(broken)
