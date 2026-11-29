"""使用者設定的 schema 與讀寫。

兩個原則：

1. **壞掉的設定檔絕不能讓播放器開不起來。** 任何解析錯誤都退回預設值。
2. **寫入必須是原子的。** 先寫暫存檔再 ``os.replace``，避免當機時留下半個 JSON。
"""

from __future__ import annotations

import contextlib
import json
import math
import os
import tempfile
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any, Literal

from aurora.core.constants import (
    EQ_BAND_HZ,
    EQ_GAIN_LIMIT_DB,
    MAX_CONFIG_BYTES,
    MAX_WINDOW_DIMENSION,
)
from aurora.core.paths import config_file

RepeatMode = Literal["off", "all", "one"]
QualityPreset = Literal["cinematic", "balanced", "performance"]
PanelName = Literal["", "playlist", "library", "lyrics", "quality", "settings", "effects"]

_PANEL_NAMES: frozenset[str] = frozenset(
    {"", "playlist", "library", "lyrics", "quality", "settings", "effects"}
)

_REPEAT_MODES: frozenset[str] = frozenset({"off", "all", "one"})
_QUALITY_PRESETS: frozenset[str] = frozenset({"cinematic", "balanced", "performance"})


@dataclass(slots=True)
class WindowGeometry:
    x: int = -1
    y: int = -1
    width: int = 1180
    height: int = 760
    # None 代表舊版設定，依原始座標推定；True 允許負座標的副螢幕。
    placed: bool | None = None

    @property
    def is_placed(self) -> bool:
        return self.placed if self.placed is not None else (self.x >= 0 and self.y >= 0)


@dataclass(slots=True)
class Config:
    """整個 app 的持久化狀態。"""

    volume: float = 0.8
    muted: bool = False
    shuffle: bool = False
    repeat: RepeatMode = "off"

    playlist: list[str] = field(default_factory=list)
    current_index: int = -1
    current_position: float = 0.0

    library_folders: list[str] = field(default_factory=list)

    window: WindowGeometry = field(default_factory=WindowGeometry)
    mini_mode: bool = False
    #: 右側面板一次只會開一個，所以用單一字串而不是好幾個布林值 ——
    #: 布林值可以組合出「兩個都開」這種不存在的狀態，字串則不會。
    #: 空字串代表全部收起。預設開播放清單，開啟後馬上看得到自己的音樂。
    open_panel: PanelName = "playlist"

    quality_preset: QualityPreset = "cinematic"
    font_scale: float = 1.0
    #: ``None`` 表示跟隨 Windows 的「顯示動畫」系統設定。
    reduce_motion: bool | None = None
    cinema_mode: bool = False

    # 音效。預設全關 —— 使用者沒開過就不該付延遲與運算成本。
    eq_enabled: bool = False
    eq_gains: list[float] = field(default_factory=lambda: [0.0] * len(EQ_BAND_HZ))
    spatial_amount: float = 0.0
    #: 耳機空間化（P2 HRTF renderer）。預設關閉 —— 它是給耳機用的，
    #: 用喇叭聽會多一層不需要的處理。
    binaural: bool = False
    #: 選用的 HRTF profile。空字串＝自動（有匯入就用第一組）、
    #: ``synthetic``＝內建合成模型。其餘是使用者匯入的檔名。
    hrtf_profile: str = ""
    #: 頻譜線索強度（空間精準度）。1.0 ＝ 資料集原樣、0.0 ＝ 音色最自然。
    #: 預設不柔化：要不要拿定位換音色是使用者的選擇。
    hrtf_accuracy: float = 1.0

    # ---------------------------------------------------------- 序列化

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> Config:
        """逐欄位挑值並做型別修正。多餘的鍵忽略，缺少的鍵用預設值。"""
        config = cls()
        known = {item.name for item in fields(cls)}

        for key, value in raw.items():
            if key not in known or key == "window":
                continue
            setattr(config, key, value)

        window = raw.get("window")
        if isinstance(window, dict):
            defaults = WindowGeometry()
            def integer(value: object, fallback: int) -> int:
                if (
                    isinstance(value, (int, float))
                    and not isinstance(value, bool)
                    and math.isfinite(value)
                ):
                    return int(value)
                if isinstance(value, str):
                    try:
                        return int(value)
                    except ValueError:
                        pass
                return fallback

            config.window = WindowGeometry(
                x=integer(window.get("x"), defaults.x),
                y=integer(window.get("y"), defaults.y),
                width=integer(window.get("width"), defaults.width),
                height=integer(window.get("height"), defaults.height),
                placed=window.get("placed") if type(window.get("placed")) is bool else None,
            )

        config._sanitize()
        return config

    def _sanitize(self) -> None:
        """把任何不合理的值拉回合法範圍。設定檔是使用者可編輯的，不能信任。"""
        def finite(value: object, default: float) -> float:
            if not isinstance(value, (int, float, str)):
                return default
            try:
                number = float(value)
            except (ValueError, OverflowError):
                return default
            return number if math.isfinite(number) else default

        defaults = Config()
        self.volume = min(max(finite(self.volume, defaults.volume), 0.0), 1.0)
        self.current_position = max(0.0, finite(self.current_position, 0.0))
        self.font_scale = min(max(finite(self.font_scale, defaults.font_scale), 0.8), 1.35)

        if not isinstance(self.repeat, str) or self.repeat not in _REPEAT_MODES:
            self.repeat = "off"
        if not isinstance(self.quality_preset, str) or self.quality_preset not in _QUALITY_PRESETS:
            self.quality_preset = "cinematic"
        if not isinstance(self.open_panel, str) or self.open_panel not in _PANEL_NAMES:
            self.open_panel = "playlist"

        self.playlist = (
            [item for item in self.playlist if isinstance(item, str) and item]
            if isinstance(self.playlist, list) else []
        )
        self.library_folders = (
            [item for item in self.library_folders if isinstance(item, str) and item]
            if isinstance(self.library_folders, list) else []
        )

        def boolean(value: object, default: bool = False) -> bool:
            if type(value) is bool:
                return value
            if isinstance(value, (int, float)) and math.isfinite(value):
                return value != 0
            if isinstance(value, str):
                lowered = value.strip().casefold()
                if lowered in {"true", "1", "yes", "on"}:
                    return True
                if lowered in {"false", "0", "no", "off", ""}:
                    return False
            return default

        self.muted = boolean(self.muted)
        self.shuffle = boolean(self.shuffle)
        self.mini_mode = boolean(self.mini_mode)
        self.cinema_mode = boolean(self.cinema_mode)

        if not self.playlist:
            self.current_index = -1
        else:
            try:
                self.current_index = min(max(int(self.current_index), -1), len(self.playlist) - 1)
            except (ValueError, OverflowError, TypeError):
                self.current_index = -1

        if self.reduce_motion is not None:
            self.reduce_motion = boolean(self.reduce_motion)

        # 音效的值全部來自使用者可編輯的 JSON，一律夾回合法範圍。
        # 段數不對就整組丟掉退回全平 —— 補零會讓使用者拿到一條他沒設定過的
        # 曲線，那比重置更難理解。
        self.eq_enabled = boolean(self.eq_enabled)
        self.eq_gains = self.eq_gains if isinstance(self.eq_gains, list) else []
        gains = [
            min(max(float(value), -EQ_GAIN_LIMIT_DB), EQ_GAIN_LIMIT_DB)
            for value in self.eq_gains
            if isinstance(value, int | float)
            and math.isfinite(finite(value, math.nan))
        ]
        self.eq_gains = gains if len(gains) == len(EQ_BAND_HZ) else [0.0] * len(EQ_BAND_HZ)
        self.spatial_amount = min(
            max(finite(self.spatial_amount, defaults.spatial_amount), 0.0), 1.0
        )
        self.binaural = boolean(self.binaural)
        self.hrtf_profile = self.hrtf_profile if isinstance(self.hrtf_profile, str) else ""
        self.hrtf_accuracy = min(max(finite(self.hrtf_accuracy, defaults.hrtf_accuracy), 0.0), 1.0)

        self.window.width = min(MAX_WINDOW_DIMENSION, max(720, int(self.window.width)))
        self.window.height = min(MAX_WINDOW_DIMENSION, max(480, int(self.window.height)))


def load_config(path: Path | None = None) -> Config:
    """讀設定；檔案不存在、格式壞掉、或內容不是物件時一律回預設值。

    編碼用 ``utf-8-sig`` 而不是 ``utf-8``：Windows 上的記事本、PowerShell 的
    ``Out-File -Encoding utf8`` 等工具寫出來的 UTF-8 都帶 BOM，而 ``json.loads``
    看到 BOM 會直接拋 JSONDecodeError —— 結果就是使用者手動編輯過設定檔之後，
    所有設定無聲無息地全部回到預設值。``utf-8-sig`` 兩種都吃得下。
    """
    try:
        target = path if path is not None else config_file()
        with target.open("rb") as stream:
            content = stream.read(MAX_CONFIG_BYTES + 1)
        if len(content) > MAX_CONFIG_BYTES:
            return Config()
        raw = json.loads(content.decode("utf-8-sig"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return Config()

    if not isinstance(raw, dict):
        return Config()

    try:
        return Config.from_dict(raw)
    except (TypeError, ValueError, OverflowError):
        return Config()


def save_config(config: Config, path: Path | None = None) -> bool:
    """原子寫入。回傳是否成功 —— 存不了設定不該中斷播放。"""
    temporary: str | None = None
    try:
        target = path if path is not None else config_file()
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(config.to_dict(), ensure_ascii=False, indent=2, allow_nan=False)
        descriptor, temporary = tempfile.mkstemp(prefix=f".{target.name}-", dir=target.parent)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(payload)
        os.replace(temporary, target)
    except (OSError, TypeError, ValueError, OverflowError):
        return False
    finally:
        if temporary is not None:
            with contextlib.suppress(OSError):
                os.unlink(temporary)
    return True
