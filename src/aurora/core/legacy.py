"""把改名前（AURORA）的設定、播放清單與 HRTF 設定檔接過來。

三個取捨：

1. **只複製，不搬走。** 舊資料夾原封不動 —— 使用者想退回舊版、或手上還有
   一份免安裝的舊版在跑，都不會因此壞掉。
2. **先確認那真的是我們的。** 改名的原因就是 Aurora 這個名字很多人在用，
   ``%APPDATA%\\Aurora`` 可能屬於別的程式；認不出來就當作沒有。
3. **不搬音樂庫快取與封面。** 那是可以重建的東西，而且 0.2.0 的快取格式
   （v2）新版本來就會丟棄。搬了只會留下指向舊資料夾的封面路徑。
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import tempfile
from pathlib import Path

from aurora.core.config import Config, load_config, save_config
from aurora.core.constants import MAX_CONFIG_BYTES
from aurora.core.paths import app_data_dir, config_file, legacy_app_data_dir

#: 0.1.0 起每一版設定檔都會寫出的鍵。三個同時出現才認定是我們的檔案。
_SIGNATURE_KEYS = frozenset({"playlist", "library_folders", "quality_preset"})


def load_startup_config() -> Config:
    """啟動時讀設定。新位置還沒有設定檔時，才去看改名前的位置。

    接過來之後立刻存一份到新位置。就算這次存檔失敗也不會弄丟東西：
    新位置仍然沒有設定檔，下次啟動會再接一次。
    """
    # os.path.exists 對讀不到的路徑回 False；Path.exists 會拋，那會讓程式開不起來。
    if os.path.exists(config_file()):
        return load_config()
    legacy = legacy_app_data_dir()
    if not _is_ours(legacy / "config.json"):
        return load_config()
    config = load_config(legacy / "config.json")
    _copy_hrtf(legacy)
    save_config(config)
    return config


def _is_ours(path: Path) -> bool:
    try:
        with path.open("rb") as stream:
            content = stream.read(MAX_CONFIG_BYTES + 1)
        if len(content) > MAX_CONFIG_BYTES:
            return False
        raw = json.loads(content.decode("utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        return False
    return isinstance(raw, dict) and raw.keys() >= _SIGNATURE_KEYS


def _copy_hrtf(legacy: Path) -> None:
    """使用者自己匯入的 HRTF 資料重建不回來，要一併帶走。

    盡力而為：失敗時播放器會退回內建合成模型，而原始檔案還在舊資料夾裡。
    """
    sources = [legacy / "hrtf.npz", *sorted((legacy / "hrtf").glob("*.npz"))]
    for source in sources:
        target = app_data_dir(create=False) / source.relative_to(legacy)
        temporary: str | None = None
        try:
            if target.exists() or not source.is_file():
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            descriptor, temporary = tempfile.mkstemp(prefix=".hrtf-", dir=target.parent)
            os.close(descriptor)
            shutil.copyfile(source, temporary)
            os.replace(temporary, target)
        except OSError:
            continue
        finally:
            if temporary is not None:
                with contextlib.suppress(OSError):
                    os.unlink(temporary)
