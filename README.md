# Novahusk 星骸

<p align="center">
  <img src="data/aurora-icon.png" width="128" alt="Novahusk 應用程式圖示">
</p>

Novahusk 是一款以封面、即時頻譜與沉浸式動效為核心的開源本機音樂播放器，並把「你現在聽到的聲音經過了什麼」攤開給你看：來源格式、有沒有重取樣、輸出到哪個裝置、藍牙走哪種編碼。每一項都標明是實測、推導、推定還是未知，不確定的就寫未知。

不連網、不需要帳號。介面使用 PySide6／Qt Quick 製作，播放層採用 miniaudio。

> 0.3.0 之前叫「AURORA 極光播放器」，因為與其他播放器撞名而改名。舊版的設定與播放清單會自動接過來。

> Windows 提供 EXE 發行包；macOS Apple Silicon 可從原始碼執行，或自行建置
> 個人使用版 `Novahusk.app`。macOS 版本沒有 Apple Developer 簽章、notarization
> 或正式安裝包。

> 專案目前進度、最新音訊結論與下一步以 [docs/CURRENT_STATUS.md](docs/CURRENT_STATUS.md) 為唯一權威入口；`PROJECT_PLAN.md` 保留歷史設計與決策演進，不再作「現在做到哪」的來源。

## 主要功能

- MP3、FLAC、WAV、OGG、OGA 播放
- 中文與其他非 ASCII 音樂路徑
- 拖入歌曲或整個音樂資料夾
- 以根目錄及子資料夾自動建立音樂庫歌單
- 大型播放清單立即開啟，標籤與封面會在背景補齊並持久化快取
- 音樂庫、播放清單、歌曲搜尋與清單返回導覽
- 播放、暫停、上一首、下一首、拖曳進度、隨機與循環播放
- 可移動的迷你播放器
- 真正覆蓋桌面的全螢幕模式
- 電影模式與不透明專屬啟動動畫
- 封面主色抽取、動態背景、即時頻譜、粒子與後製效果
- 可調整介面字體大小，設定於下次啟動時保留
- 同名 `.lrc` 歌詞載入與時間同步
- 十段等化器，附自動餘裕與 −1 dBTP true-peak 前瞻限幅器
- 空間音效（**實驗性**，預設關閉）：直達／環境分離的虛擬 5.1 上混、距離感與早期反射（耳機空間化開啟時，
  反射會與直達聲一樣經過 HRTF）
- 耳機空間化（HRTF，**實驗性**，預設關閉）：內建球形頭模型，或匯入實測 HRTF 資料集
- 可從清單切換多組 HRTF 設定檔，附「空間精準度」滑桿在定位與音色之間取捨
- 音質面板：來源格式、取樣率、位元深度、頻譜截止與削波
- 音訊端點資訊：Windows Core Audio 與 macOS Core Audio
- Windows 藍牙編碼能力推導（macOS 藍牙 codec 目前不做推定）

### 目前不支援

先講清楚，免得下載了才發現：

- 無縫播放（gapless）：兩首歌之間會有短暫停頓
- 鍵盤媒體鍵與系統媒體控制面板
- ReplayGain 音量平衡
- M4A／AAC、ALAC、Opus、APE、DSD
- 線上串流、歌詞搜尋、自動更新
- 英文與簡體中文介面（規劃中）

空間音效標成實驗性是有原因的：目前的聽測（單一聽者、單一曲目）顯示它可能讓聲音
變得不自然，而我們還沒有足夠的證據說它「更好」。預設是關的，喜歡再開。

## 使用方式

### 加入音樂

可將單一歌曲、多首歌曲或資料夾拖入播放器，也可以按左下角的資料夾按鈕選擇固定音樂目錄。

加入大型目錄時，Novahusk 會保留資料夾結構：

- 根目錄中的歌曲歸入根目錄歌單。
- 每個含有歌曲的子資料夾會成為獨立歌單。
- 在「音樂庫」點擊資料夾即可進入該歌單，不會自動播放第一首。
- 歌單頁左上角的返回按鈕可回到音樂庫。

播放清單上方可搜尋歌曲；搜尋會比對標題、演出者、專輯與檔案資訊。

### 快捷鍵

| 快捷鍵 | 功能 |
|---|---|
| `Space` | 播放／暫停 |
| `←` / `→` | 後退／前進 5 秒 |
| `Ctrl+←` / `Ctrl+→` | 上一首／下一首 |
| `↑` / `↓` | 音量增加／減少 5% |
| `M` | 靜音 |
| `Ctrl+M` | 切換迷你模式 |
| `L` | 歌詞面板 |
| `Ctrl+L` | 音樂庫 |
| `Ctrl+O` | 選擇音樂資料夾 |
| `P` | 播放清單 |
| `I` | 音質面板 |
| `E` | 音效（等化器／空間音效） |
| `Ctrl+,` | 設定 |
| `C` | 電影模式 |
| `F11` | 全螢幕 |
| `Esc` | 離開全螢幕或關閉目前面板 |

## 安裝（一般使用者）

到 [Releases](https://github.com/waydefu/MUSIC/releases) 下載
`Novahusk-<版本>-windows-x64.zip`，**完整解壓縮**後雙擊「安裝.bat」。

#### 下載後先核對檔案

安裝檔**沒有程式碼簽章**（憑證要錢，這是個人開源專案），所以 Windows SmartScreen
可能會跳出「Windows 已保護您的電腦」。請先確認檔案真的來自這裡，再決定要不要繼續：

```powershell
Get-FileHash .\Novahusk-<版本>-windows-x64.zip -Algorithm SHA256
```

把結果和 Release 頁面上的 SHA256（或同一頁的 `.zip.sha256` 檔）比對。**一致**才按
「其他資訊」→「仍要執行」；**不一致就刪掉**，不要執行，並請[開 issue](https://github.com/waydefu/MUSIC/issues) 告訴我們。
雜湊值只能證明檔案和 Release 頁面上的那一份相同，不等於有第三方替它背書。

#### 安裝做了什麼

不需要 Python、Qt 或 VC++ 可轉散發套件 —— 全部都包在裡面，也不需要
系統管理員權限。安裝腳本會做四件事：複製程式、建立開始功能表與桌面捷徑、
註冊音訊檔的「開啟方式」、登錄解除安裝資訊（之後可從「設定 → 應用程式」移除）。

從 AURORA 0.2.0 或更早的版本升級：先關掉舊版，直接執行新的「安裝.bat」就好。新版裝好
之後才會移除舊版；設定、播放清單與匯入的 HRTF 會在第一次啟動時複製過來，舊資料夾
`%APPDATA%\Aurora` 原封不動。標籤與封面快取會重新建立，釘在工作列的舊捷徑要重新釘選。

> 一定要先解壓縮再執行。直接在壓縮檔裡點 `Novahusk.exe` 會失敗 ——
> 它需要旁邊的 `_internal` 資料夾。

| | |
|---|---|
| 程式位置 | `%LOCALAPPDATA%\Programs\Novahusk` |
| 設定與播放清單 | `%APPDATA%\Novahusk` |
| 系統需求 | Windows 10 1809 以上或 Windows 11，64 位元 |
| 磁碟空間 | 約 200 MB |

### 設為預設播放器

安裝後 Novahusk 已經在「開啟方式」清單裡。要設成預設：在音樂檔上按右鍵 →
**開啟方式** → **選擇其他應用程式** → 選「Novahusk 星骸」→ 按**一律**。

Windows 10 之後不允許程式自行把自己設成預設處理常式（`UserChoice` 有雜湊
保護），這是系統刻意的防護，任何程式都繞不過去。所以這一步必須由使用者確認。

### 解除安裝

**設定 → 應用程式 → 已安裝的應用程式 → Novahusk 星骸**，
或執行安裝目錄裡的 `uninstall.ps1`。設定與播放清單預設保留，
加 `-Purge` 可一併清除。

## 從原始碼執行

### 環境需求

- Windows x64，或 macOS Apple Silicon
- Python 3.11
- [uv](https://docs.astral.sh/uv/)

目前主要驗證環境為 Windows 11 23H2（build 22631）與 macOS；macOS 只提供
自行建置的個人使用版，不提供正式安裝包。

```text
git clone https://github.com/waydefu/MUSIC.git
cd MUSIC
uv sync --dev
uv run aurora
```

只驗證 QML 能否完整載入、不開啟音訊裝置：

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
uv run aurora --validate-qml
```

macOS 的 zsh／bash 可改為：

```sh
QT_QPA_PLATFORM=offscreen uv run aurora --validate-qml
```

#### macOS：`.venv` 被標示為隱藏時

若倉庫位於 iCloud 同步的「桌面」或「文件」資料夾，macOS 可能替 `.venv`
內的 editable `.pth` 檔加上 hidden flag；Python 會略過該檔，導致
`uv run aurora` 找不到 `aurora`。只在遇到這個錯誤時，改用非點開頭的環境名稱：

```sh
export UV_PROJECT_ENVIRONMENT=venv
uv sync --dev
uv run aurora
```

離屏驗證則為：

```sh
QT_QPA_PLATFORM=offscreen UV_PROJECT_ENVIRONMENT=venv uv run aurora --validate-qml
```

## 建置 Windows EXE

```powershell
uv sync --dev
uv run python tools/build_exe.py
```

輸出位置：

```text
dist/Novahusk/Novahusk.exe
```

建置腳本使用 PyInstaller `onedir` 模式，會一併收集 Qt QML、應用程式圖示、miniaudio 與 `_cffi_backend`。請勿刪除 EXE 旁的 `_internal` 目錄，否則程式無法啟動。

## 建置 macOS 個人使用版

只支援 Apple Silicon（arm64）。在 macOS 的專案根目錄執行：

```sh
uv sync --dev
uv run python tools/build_app.py --verify
```

輸出位置：

```text
dist/Novahusk.app
```

這是 PyInstaller `onedir` app bundle，會一併收集 Qt Quick／QML、Cocoa platform
plugin、Novahusk 圖示、著色器、miniaudio、`_miniaudio` 與 `_cffi_backend`。
PyInstaller 也會留下 `dist/Novahusk-macos` 收集目錄；它是建置副產物，
`Novahusk.app` 本身可獨立移動與開啟。

第一次開啟時，請在 Finder 對 `Novahusk.app` 按右鍵 → **打開** → 再確認
**打開**。之後可直接雙擊，或在專案根目錄用終端機啟動：

```sh
open dist/Novahusk.app
```

這個 bundle 是個人自用版本，沒有 Apple Developer 簽章或 notarization；也不包含
DMG、檔案關聯或自動更新。設定、播放清單與封面快取會寫入
`~/Library/Application Support/Novahusk`，不會寫進 `.app`。

建置腳本不會自動刪除或覆寫既有產物。若輸出已存在，請先自行移走
`dist/Novahusk.app` 與 `dist/Novahusk-macos`，或以這個指令只驗證現有產物：

```sh
uv run python tools/build_app.py --skip-build --verify
```

若專案位於 iCloud 同步的「桌面」，建置腳本會先在 `/private/tmp` 完成
PyInstaller 的 ad-hoc bundle 簽署與 strict 驗證，再把產物移入 `dist/`；Finder／File
Provider 搬移後加入的 metadata 不會被誤判為程式碼簽署失效。這不是 Apple Developer
簽章或 notarization。

## 品質檢查

```powershell
uv run python tools/make_test_audio.py   # 只需跑一次，產生測試素材
uv run ruff check .
uv run mypy
uv run pytest
$env:QT_QPA_PLATFORM = "offscreen"
uv run aurora --validate-qml
```

這些檢查**也會由 GitHub Actions 自動跑**（Windows 與 macOS 兩個 job，
見 `.github/workflows/ci.yml`），本機執行只是為了快速回饋。

macOS 的 mypy 要排除 Windows 專屬模組；以這行取代上面的 `uv run mypy`：

```sh
uv run mypy --exclude 'platform_win' --follow-imports=silent
```

最近一次雙平台驗證基準（2026-11-24，PR #58 最終 head `6995971`；詳見 [目前狀態](docs/CURRENT_STATUS.md)）：

- Windows：Ruff 通過；mypy 47 個來源檔／0 errors；pytest 695 passed、2 skipped、3 deselected；QML 離屏載入通過。
- macOS：Ruff 通過；mypy 42 個來源檔／0 errors；pytest 671 passed、1 skipped、3 deselected；QML 離屏載入通過。
- 兩平台 core/audio branch-enabled coverage 為 93%，keyboard smoke 與 frozen bundle 驗證亦通過（僅代表該提交、非設備實測）。
- `--validate-qml` 把 QQml runtime warning／binding error 視為失敗，不再只檢查 root object 是否載入。
- 封裝敏感 PR 會在 required job 內額外建立 frozen bundle：Windows 執行 `tools/build_exe.py --verify`，macOS 執行 `tools/build_app.py --verify`。
- installer、乾淨機 cold-start、GUI 外觀與實際播放仍需發行前人工驗收。

CI 蓋不到、只能在實機做的：實際出聲的音訊測試、GUI 外觀、installer／檔案關聯／cold-start，
以及 callback 效能的權威數字（`tools/bench_callback.py --device`）。

測試素材由 `tools/make_test_audio.py` 產生到 `tests/_generated/`（需要 `ffmpeg`，
不進版控）。**素材不存在時相關測試會 skip 而不是失敗** —— 即使 pytest 結果為綠燈，也不是完整的套件。

標記為 `audio` 的三個測試會實際開啟音訊裝置（預設會跑，`-m "not audio"` 可排除）。
`platform_win` 的測試則以 `sys.platform` 判斷，非 Windows 環境自動跳過。

## 音訊與音質分析說明

- 播放路徑使用 miniaudio `stream_file`，可處理中文路徑。
- 專案刻意不使用 miniaudio `decode_file`，因為它在 Windows 非 ASCII 路徑上不可靠。
- 即時頻譜使用 64 個頻帶與峰值保持顯示。
- 頻譜截止只是一種來源品質推估，不等同編碼器提供的絕對證明。
- 「無損容器」只說明檔案格式是無損的（FLAC、WAV），**不保證內容沒有經過有損壓縮**。
  單憑頻譜看不出來，所以介面不會判定某個檔案是「假無損」。
- 藍牙編碼資訊來自 Windows 端點、裝置列舉與登錄資料推導，無法取得時會清楚標示為推定或未知。

## 專案結構

完整的模組責任、依賴方向、執行緒邊界與「點歌到出聲」時序請見 [ARCHITECTURE.md](ARCHITECTURE.md)。

```text
src/aurora/
├── audio/         # 播放引擎、頻譜與音質分析
├── bridge/        # Python/QML 控制器、Qt 模型與背景 metadata 協調
├── core/          # 設定、常數、共用資料型別與所有 DSP 處理器
├── library/       # 音樂掃描、metadata、封面與快取
├── platform/      # 跨平台能力契約與各平台 adapter
├── platform_win/  # Windows Core Audio 與藍牙實作細節
└── qml/           # 主介面、面板、圖示與動效

tests/             # 單元、整合及 Windows 音訊測試
tools/             # Windows EXE、macOS app bundle、HRTF 匯入與聽測工具
packaging/         # 安裝／解除安裝腳本與發行說明
data/              # 應用程式圖示與資料資源
```

程式協作 agent 的作業規範（驗證契約、不變量、安全邊界）見 [AGENTS.md](AGENTS.md)。

### 點歌載入效能

播放清單還原與資料夾歌單採兩階段載入：主執行緒先用持久化快取或輕量檔案資訊建立清單，只同步解析即將播放的一首；其餘歌曲的標籤、時長與封面由背景執行緒分批補齊。載入成本因此不再隨歷史播放清單長度線性阻塞 UI，外部從檔案總管開歌也會先建立音訊串流，再處理非關鍵的音樂庫列舉。

## 已知平台限制

- Windows 的藍牙編碼資訊依賴 Core Audio、Windows Registry 與 Win32 API；macOS 目前不推定藍牙 codec，會降級為未知。
- macOS 可從原始碼執行，也可自行建置沒有 Apple Developer 簽章、未 notarize
  的 Apple Silicon 個人使用版 app bundle；目前沒有正式安裝包、DMG 或檔案關聯。
- Linux 尚未提供平台介面實作或正式安裝包。
- 音質推估會受到母帶、濾波器、取樣率與編碼器設定影響，結果應視為分析提示。

## 授權

本專案採 **GNU General Public License v3.0**，全文見 [LICENSE](LICENSE)。

選 GPL 不是偏好而是相依關係決定的。播放器直接使用 `mutagen` 讀取標籤，
而它是 GPL-2.0-or-later；Qt 綁定 `PySide6` 則是 LGPL-3.0 / GPL-2.0 / GPL-3.0
三擇一。把這些一起打包成執行檔散布時，整體必須以 GPL 相容的條款釋出，
GPL-3.0 是唯一同時滿足兩者的乾淨選擇。

| 相依套件 | 授權 |
|---|---|
| PySide6 / shiboken6 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only |
| mutagen | GPL-2.0-or-later |
| miniaudio | MIT |
| numpy | BSD-3-Clause 等 |
| cffi | MIT-0 |

發行壓縮檔內附 `THIRD-PARTY-LICENSES.txt`，列出打包進去的主要元件、版本與授權全文，
以及 Qt 與 PySide6 的原始碼位置。Qt 與 Python 內部再使用的第三方元件，以清單裡的官方頁面為準。

這代表：你可以自由使用、修改與再散布，但**改作後的版本也必須以 GPL 釋出並附上原始碼**。
如果需要用在不能開源的專案裡，得先把 `mutagen` 換成授權寬鬆的替代品
（例如 MIT 的 `tinytag`），並改用 PySide6 的商業授權。

## 專案連結

- GitHub：<https://github.com/waydefu/MUSIC>
- 預設分支：`main`
- Releases：<https://github.com/waydefu/MUSIC/releases>
