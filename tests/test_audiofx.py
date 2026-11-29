"""等化器／空間音效 ViewModel 的測試。

這一層不做 DSP，所以這裡驗的是**接線**：級聯有沒有在對的時候掛上去、
設定有沒有存對、以及停用時使用者調好的曲線會不會被弄丟。

最後一條特別重要 —— 它是開發時真的寫錯過的地方：停用時處理器會被填成
全平（不然 graph 裡還是會跑 FFT），如果 UI 從處理器讀值，滑桿就會歸零、
使用者的曲線憑空消失。設定檔才是增益的唯一真相來源。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication

from aurora.audio.engine import AudioEngine
from aurora.bridge.audiofx import AudioFxController
from aurora.core import hrtf as hrtf_module
from aurora.core.config import Config
from aurora.core.constants import EQ_BAND_HZ, EQ_GAIN_LIMIT_DB
from aurora.core.dynamics import Limiter, OutputMeter
from aurora.core.eq import GraphicEqualizer
from aurora.core.reflections import EarlyReflections
from aurora.core.spatial import SpatialUpmix

#: 掛上去的級聯應該長什麼樣。用型別而不是數量斷言 —— 數量對不上時
#: 只會說「4 != 5」，型別對不上時會直接指出少了哪一級。
EXPECTED_CHAIN = (GraphicEqualizer, SpatialUpmix, EarlyReflections, Limiter, OutputMeter)


def _chain_types(engine: AudioEngine) -> tuple[type, ...]:
    return tuple(type(stage) for stage in engine.graph.stages)

BANDS = len(EQ_BAND_HZ)


def _app() -> QCoreApplication:
    return QCoreApplication.instance() or QCoreApplication([])


@pytest.fixture
def fx(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> object:
    """把 HRTF 的兩個查詢位置指到空目錄。

    不隔離的話，開發者自己匯入過的 profile 會被算進來，同一套測試在
    有資料的機器上與 CI 上驗的就不是同一件事 —— 這個檔案已經因此紅過
    一次（`setHrtfProfile` 那條）。
    """
    monkeypatch.setattr(hrtf_module, "hrtf_dir", lambda: tmp_path / "hrtf")
    monkeypatch.setattr(hrtf_module, "hrtf_file", lambda: tmp_path / "hrtf.npz")
    _app()
    engine = AudioEngine()
    config = Config()
    controller = AudioFxController(engine, config)
    yield controller, engine, config
    engine.close()


# ------------------------------------------------------------------ 預設狀態


def test_everything_is_off_by_default(fx: object) -> None:
    """使用者沒開過音效就不該付任何代價 —— 沒有級聯、沒有延遲。"""
    controller, engine, _ = fx
    assert not controller.eqEnabled
    assert controller.spatialAmount == 0.0
    assert engine.graph.stages == ()
    assert controller.latencyMs == 0.0


def test_enabling_a_flat_eq_installs_nothing(fx: object) -> None:
    """全平的 EQ 等於沒有 EQ。開關打開但曲線沒動時不該掛級聯。

    否則使用者只是好奇按了開關，就白白付了限幅器的延遲與運算。
    """
    controller, engine, _ = fx
    controller.setEqEnabled(True)
    assert controller.eqEnabled
    assert engine.graph.stages == ()
    assert controller.latencyMs == 0.0


# ------------------------------------------------------------------ 掛載時機


def test_a_boosted_band_installs_the_chain(fx: object) -> None:
    controller, engine, _ = fx
    controller.setEqEnabled(True)
    controller.setBandGain(5, 6.0)

    assert _chain_types(engine) == EXPECTED_CHAIN
    assert controller.latencyMs > 0.0


def test_spatial_alone_installs_the_chain(fx: object) -> None:
    controller, engine, _ = fx
    controller.setSpatialAmount(0.5)
    assert _chain_types(engine) == EXPECTED_CHAIN
    assert controller.latencyMs > 0.0


def test_turning_everything_off_removes_the_chain(fx: object) -> None:
    controller, engine, _ = fx
    controller.setEqEnabled(True)
    controller.setBandGain(3, 8.0)
    controller.setSpatialAmount(0.7)
    assert engine.graph.stages != ()

    controller.setEqEnabled(False)
    controller.setSpatialAmount(0.0)
    assert engine.graph.stages == ()
    assert controller.latencyMs == 0.0


def _longest_silent_run(samples: object) -> int:
    import numpy as np

    silent = np.abs(np.asarray(samples)) < 1e-6
    if not silent.any():
        return 0
    # 連段長度：找出每段 True 的起訖。
    edges = np.diff(np.concatenate(([0], silent.astype(np.int8), [0])))
    return int((np.flatnonzero(edges == -1) - np.flatnonzero(edges == 1)).max())


@pytest.mark.parametrize(
    "move",
    [
        lambda c: c.setSpatialAmount(0.55),
        lambda c: c.setBandGain(5, 1.0),
        lambda c: c.setBinauralEnabled(True),
    ],
    ids=["spatial", "eq-band", "binaural"],
)
def test_moving_a_slider_does_not_interrupt_the_audio(fx: object, move) -> None:
    """拖滑桿時聲音不可以斷。

    這條是實測抓到的：UI 每動一格就重建級聯，而級聯會對每一級重新
    prepare —— Spatial 的輸出佇列因此被清空、重新預填一個視窗的靜音。
    修正前每一格都有 2121 樣本（44 ms）的斷音，拖一次滑桿就斷好幾次。
    """
    import numpy as np

    controller, engine, _ = fx
    controller.setEqEnabled(True)
    controller.setSpatialAmount(0.5)

    rate = engine.sample_rate
    t = np.arange(rate * 2) / rate
    tone = 0.3 * np.sin(2 * np.pi * 440.0 * t)
    signal = np.stack([tone, tone * 0.9], axis=1).astype(np.float32)

    block = 1024
    out = []
    for index, start in enumerate(range(0, len(signal), block)):
        if index == 50:
            move(controller)
        chunk = signal[start : start + block].reshape(-1).copy()
        engine.graph.process(chunk)
        out.append(chunk.reshape(-1, 2)[:, 0])
    left = np.concatenate(out)

    # 開頭的預填靜音是正常的（那就是申報的延遲），只看穩態之後。
    steady = left[20 * block :]
    assert _longest_silent_run(steady) < 8
    assert not engine.graph.degraded


# ------------------------------------------------------------------ 曲線不可以憑空消失


def test_disabling_keeps_the_user_curve(fx: object) -> None:
    """**這是實作時寫錯過的地方。**

    停用時處理器被填成全平，但 UI 顯示的曲線必須留著 —— 不然使用者
    關掉再打開，辛苦調的設定就沒了。
    """
    controller, _, config = fx
    controller.setEqEnabled(True)
    controller.setBandGain(0, 9.0)
    controller.setBandGain(9, -6.0)

    controller.setEqEnabled(False)
    assert controller.bandGains[0] == pytest.approx(9.0)
    assert controller.bandGains[9] == pytest.approx(-6.0)
    assert config.eq_gains[0] == pytest.approx(9.0)

    controller.setEqEnabled(True)
    assert controller.bandGains[0] == pytest.approx(9.0)


def test_reset_zeroes_every_band(fx: object) -> None:
    controller, engine, _ = fx
    controller.setEqEnabled(True)
    controller.setBandGain(2, 10.0)
    controller.resetEq()

    assert all(value == 0.0 for value in controller.bandGains)
    # 歸零之後又變成全平，級聯要跟著卸下來。
    assert engine.graph.stages == ()


# ------------------------------------------------------------------ 設定持久化


def test_settings_are_written_to_config(fx: object) -> None:
    controller, _, config = fx
    controller.setEqEnabled(True)
    controller.setBandGain(4, 5.0)
    controller.setSpatialAmount(0.35)

    assert config.eq_enabled is True
    assert config.eq_gains[4] == pytest.approx(5.0)
    assert config.spatial_amount == pytest.approx(0.35)


def test_settings_are_restored_from_config() -> None:
    _app()
    engine = AudioEngine()
    config = Config()
    config.eq_enabled = True
    config.eq_gains = [3.0] * BANDS
    config.spatial_amount = 0.8

    controller = AudioFxController(engine, config)
    try:
        assert controller.eqEnabled
        assert controller.bandGains[0] == pytest.approx(3.0)
        assert controller.spatialAmount == pytest.approx(0.8)
        assert _chain_types(engine) == EXPECTED_CHAIN
    finally:
        engine.close()


def test_gains_are_clamped_before_being_stored(fx: object) -> None:
    """設定檔不該累積超出範圍的數字，否則之後很難分辨是誰寫壞的。"""
    controller, _, config = fx
    controller.setEqEnabled(True)
    controller.setBandGain(1, 999.0)
    assert config.eq_gains[1] == pytest.approx(EQ_GAIN_LIMIT_DB)
    assert controller.bandGains[1] == pytest.approx(EQ_GAIN_LIMIT_DB)


def test_out_of_range_band_index_is_ignored(fx: object) -> None:
    controller, _, _ = fx
    before = list(controller.bandGains)
    controller.setBandGain(-1, 6.0)
    controller.setBandGain(BANDS + 5, 6.0)
    assert controller.bandGains == before


# ------------------------------------------------------------------ 顯示用資訊


def test_headroom_explains_why_boosting_is_not_louder(fx: object) -> None:
    """UI 要能解釋「拉高了卻沒變大聲」，不然使用者會以為滑桿壞了。"""
    controller, _, _ = fx
    controller.setEqEnabled(True)
    controller.setBandGain(6, 8.0)
    assert controller.headroomDb == pytest.approx(-8.0)

    controller.setEqEnabled(False)
    assert controller.headroomDb == 0.0


def test_headroom_ignores_unrepresentable_high_band_on_low_rate_output() -> None:
    """高頻控制點超出 Nyquist 時不能把整段可聽頻率平白壓低。"""
    _app()
    engine = AudioEngine(16000)
    try:
        controller = AudioFxController(engine, Config())
        controller.setEqEnabled(True)
        controller.setBandGain(BANDS - 1, 12.0)
        assert controller.bandGains[-1] == pytest.approx(12.0)
        assert controller.headroomDb == pytest.approx(0.0)
        assert engine.graph.stages == ()

        # 相同曲線在耳機恢復 48 kHz 後必須重新生效，不能因為此前
        # 16 kHz 沒有 stage 就一直維持旁路。
        assert engine.configure_output(48000)
        controller.on_output_rate_changed()
        assert controller.headroomDb == pytest.approx(-12.0)
        assert _chain_types(engine) == EXPECTED_CHAIN

        # 而且切回較低取樣率要再次卸下實際無效的處理器與 limiter。
        assert engine.configure_output(16000)
        controller.on_output_rate_changed()
        assert controller.headroomDb == pytest.approx(0.0)
        assert engine.graph.stages == ()
    finally:
        engine.close()


def test_band_labels_match_band_count(fx: object) -> None:
    controller, _, _ = fx
    assert len(controller.bandLabels) == BANDS
    assert controller.gainLimit == pytest.approx(EQ_GAIN_LIMIT_DB)


# ------------------------------------------------------------------ 降級回報


def test_poll_surfaces_a_degraded_graph(fx: object) -> None:
    """回呼裡不能發 Qt signal，所以降級要靠主執行緒輪詢撈出來。"""
    import numpy as np

    controller, engine, _ = fx

    class Exploding:
        def prepare(self, sample_rate: int, channels: int, max_frames: int) -> None: ...
        def process(self, buf: object) -> None:
            raise RuntimeError("boom")
        def reset(self) -> None: ...
        @property
        def latency_frames(self) -> int:
            return 0

    engine.graph.set_stages((Exploding(),))
    engine.graph.process(np.zeros(512, dtype=np.float32))
    assert engine.graph.degraded

    seen: list[str] = []
    controller.degraded.connect(seen.append)
    controller.poll()
    assert seen and "boom" in seen[0]

    # 事件只該回報一次，不然每個 UI 幀都會跳一次提示。
    controller.poll()
    assert len(seen) == 1


# ------------------------------------------------------------------ 耳機空間化


def test_binaural_is_off_by_default(fx: object) -> None:
    """它是給耳機用的，用喇叭聽只是多一層處理。預設關閉。"""
    controller, _, _ = fx
    assert not controller.binauralEnabled


def test_toggling_binaural_reaches_the_processor_and_the_config(fx: object) -> None:
    controller, _, config = fx
    controller.setBinauralEnabled(True)
    assert controller.binauralEnabled
    assert config.binaural


def test_binaural_does_not_install_a_stage_by_itself(fx: object) -> None:
    """它換掉的是空間音效的 renderer，不是新的一級。

    空間音效關著時打開它不該讓 graph 多出東西 —— 否則使用者只是好奇按了
    開關，就白白付了一整級 STFT 的成本。
    """
    controller, engine, _ = fx
    controller.setBinauralEnabled(True)
    assert engine.graph.stages == ()


def test_binaural_reports_the_synthetic_model_without_imported_data(fx: object) -> None:
    """選了合成模型就要照實說是合成模型，不能冒充完成品。

    明確選 synthetic 而不是靠「剛好沒匯入」—— 後者會讓這條測試在開發者
    機器上（有匯入資料）與 CI 上驗到不同的東西。
    """
    controller, _, _ = fx
    controller.setHrtfProfile("synthetic")
    controller.setBinauralEnabled(True)
    assert not controller.hrtfIsMeasured


def test_synthetic_is_always_offered_as_a_profile(fx: object) -> None:
    """A/B 需要一個明確的對照組，所以內建模型必須永遠在清單裡的第一個。"""
    controller, _, _ = fx
    assert controller.hrtfProfiles[0] == "synthetic"


def test_choosing_a_profile_reaches_the_config(fx: object) -> None:
    """明確選了合成模型就要記住，即使當下「自動」解析出來也是它。

    這條在 CI 上紅過：原本比的是「解析後生效的那一組」，而沒有匯入任何資料
    的機器上那本來就是合成模型，於是提早返回、設定沒寫進去。有匯入資料的
    開發機則會通過 —— 又一個機器相依的測試。現在比的是設定裡存的值。
    """
    controller, _, config = fx
    assert config.hrtf_profile == "", "預設應該是「自動」"
    controller.setHrtfProfile("synthetic")
    assert config.hrtf_profile == "synthetic"
    assert controller.hrtfProfile == "synthetic"


def test_spatial_accuracy_defaults_to_full(fx: object) -> None:
    """預設給使用者「資料集原本的樣子」，要不要拿定位換音色是他的選擇。"""
    controller, _, _ = fx
    assert controller.hrtfAccuracy == 1.0


def test_spatial_accuracy_reaches_the_processor_and_the_config(fx: object) -> None:
    controller, _, config = fx
    controller.setHrtfAccuracy(0.5)
    assert controller.hrtfAccuracy == pytest.approx(0.5)
    assert config.hrtf_accuracy == pytest.approx(0.5)

def test_linked_spatial_controls_publish_as_one_block(fx: object, monkeypatch) -> None:
    """模擬 UI 在兩個 stage 中間更新：當前回呼仍須使用舊的一整組。"""
    import numpy as np

    controller, engine, _ = fx
    controller.setSpatialAmount(0.5)
    spatial, reflections = engine.graph.stages[1:3]
    observed = []
    spatial_original = spatial._process_snapshot
    reflections_original = reflections._process_snapshot

    def spatial_probe(request, state, buf):
        observed.append(("spatial", request[0], state is not None))
        spatial_original(request, state, buf)
        if len(observed) == 1:
            controller.setSpatialAmount(0.75)
            controller.setBinauralEnabled(True)

    def reflections_probe(request, state, buf):
        observed.append(("reflections", request[0], state is not None))
        reflections_original(request, state, buf)

    monkeypatch.setattr(spatial, "_process_snapshot", spatial_probe)
    monkeypatch.setattr(reflections, "_process_snapshot", reflections_probe)
    engine.graph.publish_controls()
    engine.graph.process(np.zeros(1024, dtype=np.float32))
    assert not engine.graph.degraded
    assert observed == [("spatial", 0.5, False), ("reflections", 0.5, False)]
    engine.graph.process(np.zeros(1024, dtype=np.float32))
    assert not engine.graph.degraded
    assert observed[2:] == [("spatial", 0.75, True), ("reflections", 0.75, True)]
