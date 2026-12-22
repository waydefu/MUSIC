"""把各路資訊組裝成一份完整的訊號鏈報告。

輸出長這樣（由 QualityPanel 呈現）::

    來源  FLAC · 44.1 kHz / 16-bit / 立體聲 · 無損容器    ✓推導
      ↓   解碼為 32-bit float
    引擎  44.1 kHz → 48 kHz                      ⚠ 有重取樣
      ↓
    輸出  AirPods Pro · 藍牙 A2DP · 立體聲              ✓實測
    端點  48 kHz / 16-bit                                ✓實測
    編碼  AAC                                            ⓘ推定
    量測  頻譜截止 20.8 kHz → 內容頻寬（非編碼證明）         ✓實測

純邏輯，可對造出來的 EndpointInfo 直接斷言輸出內容。
"""

from __future__ import annotations

from aurora.core.models import (
    AudioFormat,
    ChainStage,
    CodecInfo,
    Confidence,
    EndpointInfo,
    LevelStats,
    QualityReport,
    RolloffResult,
    Track,
    TransportKind,
)

#: 星等扣分表。滿分 5 星，扣完夾在 1..5。
_PENALTY_HFP = 3
_PENALTY_A2DP = 1
_PENALTY_LOSSY_SOURCE = 1
_PENALTY_RESAMPLE = 1
_PENALTY_CLIPPING = 1

#: 少量近滿刻度框可能是合法母帶；超過滿刻度的樣本則一律警示。
_CLIPPING_TOLERANCE = 8

def _has_clipping_risk(levels: LevelStats) -> bool:
    """分清連續削波事件數、接近滿刻度框數與確定超滿刻度樣本數。

    舊版測試/呼叫者可能只提供 clipped_runs；僅在缺少框總數時使用
    舊指標作保守回退，實際 Analyzer 不再把單一長 run 當成一次樣本。
    """
    return bool(
        levels.overrange_samples
        or levels.hot_frames > _CLIPPING_TOLERANCE
        or (levels.total_frames == 0 and levels.clipped_runs > _CLIPPING_TOLERANCE)
    )


def _source_stage(track: Track | None) -> ChainStage:
    if track is None or track.fmt is None:
        return ChainStage("來源", "尚未載入曲目", Confidence.UNKNOWN)

    parts = [track.codec.upper() or "未知格式", track.fmt.describe()]
    # 只知道容器是無損格式，不知道裡面的內容是不是從有損檔轉過來的。
    parts.append("無損容器" if track.lossless else "有損")
    if track.bitrate_kbps:
        parts.append(f"{track.bitrate_kbps} kbps")
    return ChainStage("來源", " · ".join(parts), Confidence.DERIVED)


def _engine_stage(source: AudioFormat | None, engine: AudioFormat | None) -> ChainStage:
    if engine is None:
        return ChainStage("引擎", "尚未啟動", Confidence.UNKNOWN)

    if source is None:
        return ChainStage(
            "引擎", f"{engine.sample_rate / 1000:g} kHz / 32-bit float", Confidence.MEASURED
        )

    if source.sample_rate == engine.sample_rate:
        return ChainStage(
            "引擎", f"{engine.sample_rate / 1000:g} kHz · 未重取樣", Confidence.MEASURED
        )

    return ChainStage(
        "引擎",
        f"{source.sample_rate / 1000:g} kHz → {engine.sample_rate / 1000:g} kHz",
        Confidence.MEASURED,
        warn=True,
    )


def _output_stage(endpoint: EndpointInfo | None) -> ChainStage:
    if endpoint is None:
        return ChainStage("輸出", "找不到輸出裝置", Confidence.UNKNOWN, warn=True)

    fmt = endpoint.effective_format
    channels = fmt.channel_label if fmt else "未知聲道"
    return ChainStage(
        "輸出",
        f"{endpoint.friendly_name} · {endpoint.transport.label} · {channels}",
        Confidence.MEASURED,
        warn=endpoint.transport is TransportKind.BLUETOOTH_HFP,
    )


def _endpoint_stage(endpoint: EndpointInfo | None) -> ChainStage:
    fmt = endpoint.effective_format if endpoint else None
    if fmt is None:
        return ChainStage("端點", "讀不到端點格式", Confidence.UNKNOWN)
    return ChainStage("端點", fmt.describe(), Confidence.MEASURED)


def _codec_stage(codec: CodecInfo) -> ChainStage:
    return ChainStage("編碼", codec.name, codec.confidence)


def _measurement_stage(rolloff: RolloffResult, levels: LevelStats | None) -> ChainStage:
    if not rolloff.enough_data:
        return ChainStage("量測", "累積樣本不足，尚無法判斷", Confidence.UNKNOWN)

    detail = f"頻譜截止 {(rolloff.cutoff_hz or 0) / 1000:.1f} kHz → {rolloff.label}"
    if levels is not None and levels.clipped_runs:
        detail += f" · 近滿刻度連段 {levels.clipped_runs} 處"
    if levels is not None and levels.overrange_samples:
        detail += f" · 超滿刻度樣本 {levels.overrange_samples}"
    if levels is not None and levels.missed_frames:
        detail += f" · 分析遺漏 {levels.missed_frames} 框"
    # 截止值本身是實測的，但引擎取樣率壓在來源之下時，「來源有多好」這個
    # 結論並不是量出來的 —— 不能掛 ✓實測 讓它冒充事實。
    confidence = Confidence.UNKNOWN if rolloff.analysis_limited else Confidence.MEASURED
    return ChainStage(
        "量測", detail, confidence,
        warn=bool(levels and (levels.overrange_samples or levels.missed_frames)),
    )


def _collect_warnings(
    endpoint: EndpointInfo | None,
    source: AudioFormat | None,
    engine: AudioFormat | None,
    rolloff: RolloffResult,
    levels: LevelStats | None,
    hfp_also_connected: bool,
) -> list[str]:
    warnings: list[str] = []

    if endpoint is not None and endpoint.transport is TransportKind.BLUETOOTH_HFP:
        warnings.append(
            "目前走的是藍牙通話模式（HFP），頻寬只有音樂模式的一小部分，"
            "音質會嚴重受限。關閉正在佔用麥克風的程式即可切回 A2DP。"
        )
    elif hfp_also_connected:
        warnings.append(
            "偵測到同一支耳機的 Hands-Free 端點也在連線。"
            "若音質突然變差，多半是被某個程式搶去當通話裝置了。"
        )

    # 這裡比的是「來源 vs 引擎」，文案就必須說引擎。以前寫成「輸出端點」，
    # 結果引擎卡在過渡取樣率時，警告會跟下面的端點那一段自相矛盾
    # （警告說端點 24 kHz，端點那一列卻寫 48 kHz），把人指向錯的一層。
    if source is not None and engine is not None and source.sample_rate != engine.sample_rate:
        warnings.append(
            f"來源 {source.sample_rate} Hz 與引擎 {engine.sample_rate} Hz 不一致，"
            "訊號經過一次重取樣。"
        )

    endpoint_format = endpoint.effective_format if endpoint is not None else None
    if (
        engine is not None
        and endpoint_format is not None
        and engine.sample_rate != endpoint_format.sample_rate
    ):
        warnings.append(
            f"引擎 {engine.sample_rate} Hz 與輸出端點 {endpoint_format.sample_rate} Hz 不一致，"
            "系統會再重取樣一次。端點格式剛換過的話，下一輪輪詢就會對齊。"
        )

    if levels is not None:
        if levels.overrange_samples:
            warnings.append(
                f"來源 PCM 有 {levels.overrange_samples} 個超過 ±1.0 的樣本"
                f"（峰值 {levels.peak_db:.1f} dBFS）。"
            )
        elif _has_clipping_risk(levels):
            warnings.append(
                f"來源有 {levels.hot_frames or levels.clipped_runs} 個近滿刻度框；"
                "可能為母帶壓限，未必是實際削波。"
            )
        if levels.missed_frames:
            warnings.append(
                f"音質分析遺漏了 {levels.missed_frames} 個框，量測並非完整曲目證據。"
            )

    return warnings


def _rate(
    endpoint: EndpointInfo | None,
    track: Track | None,
    source: AudioFormat | None,
    engine: AudioFormat | None,
    rolloff: RolloffResult,
    levels: LevelStats | None,
) -> int:
    # 連來源、處理格式、輸出端點與頻譜量測都不存在時，5 顆星只表示
    # 「還沒收到負面證據」，不能冒充經驗證的優良訊號鏈。0 是未評級，
    # 不是音質極差；已知來源/裝置的暫時缺少頻譜不因此扣分。
    if track is None and engine is None and endpoint is None and not rolloff.enough_data:
        return 0
    penalty = 0

    if endpoint is not None:
        if endpoint.transport is TransportKind.BLUETOOTH_HFP:
            penalty += _PENALTY_HFP
        elif endpoint.transport is TransportKind.BLUETOOTH_A2DP:
            penalty += _PENALTY_A2DP

    if track is not None and not track.lossless:
        penalty += _PENALTY_LOSSY_SOURCE

    if source is not None and engine is not None and source.sample_rate != engine.sample_rate:
        penalty += _PENALTY_RESAMPLE

    # 單一截止頻率不證明有損轉無損；不得據此扣分。
    if levels is not None and _has_clipping_risk(levels):
        penalty += _PENALTY_CLIPPING

    return max(1, min(5, 5 - penalty))


def build_report(
    *,
    track: Track | None,
    engine_format: AudioFormat | None,
    endpoint: EndpointInfo | None,
    codec: CodecInfo,
    rolloff: RolloffResult,
    levels: LevelStats | None = None,
    hfp_also_connected: bool = False,
) -> QualityReport:
    """組裝完整報告。這是 QualityPanel 唯一需要呼叫的入口。"""
    source = track.fmt if track else None

    stages = (
        _source_stage(track),
        _engine_stage(source, engine_format),
        _output_stage(endpoint),
        _endpoint_stage(endpoint),
        _codec_stage(codec),
        _measurement_stage(rolloff, levels),
    )
    warnings = _collect_warnings(
        endpoint, source, engine_format, rolloff, levels, hfp_also_connected
    )

    return QualityReport(
        stages=stages,
        codec=codec,
        rolloff=rolloff,
        levels=levels,
        stars=_rate(endpoint, track, source, engine_format, rolloff, levels),
        warnings=tuple(warnings),
    )
