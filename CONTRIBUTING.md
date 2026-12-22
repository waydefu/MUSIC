# 參與 Novahusk 星骸

回報問題、提建議、改程式、測試與改文件都歡迎，中文或英文都可以。
本頁只講怎麼參與；架構、驗證契約與基準數字各有自己的文件，這裡只放連結，不複製內容。

## 回報問題或提建議

到 [Issues](https://github.com/waydefu/MUSIC/issues/new/choose) 選範本。先搜尋有沒有人提過。

- issue 是公開的，截圖與路徑裡的使用者名稱請先遮掉。
- 不要上傳有版權的歌曲；寫明格式、取樣率與位元深度通常就夠了。
- **安全性漏洞不要開公開 issue 寫細節**，請照 [SECURITY.md](SECURITY.md) 處理。

不寫程式也幫得上忙：在不同的 Windows 版本、耳機與藍牙裝置上實測。
CI 沒有音訊裝置，也看不到畫面，這些只有真人能確認。

## 準備開發環境

需要 Python 3.11、[uv](https://docs.astral.sh/uv/) 與 `ffmpeg`（只用來產生測試素材）。
先 fork 再 clone 你自己的 fork，然後在專案根目錄執行。PowerShell：

```powershell
uv sync --locked --dev
$env:PYTHONUTF8 = "1"; uv run python tools/make_test_audio.py
uv run aurora
```

macOS 的 zsh／bash：

```sh
uv sync --locked --dev
PYTHONUTF8=1 uv run python tools/make_test_audio.py
uv run aurora
```

測試素材只需產生一次。**少了素材，相關測試會跳過而不是失敗**，看到大量 skip 就代表沒有測完整。
macOS 找不到 `aurora` 模組時，見 [README](README.md) 的「`.venv` 被標示為隱藏時」。

## 動手之前

- 大的改動先開 issue 談方向：跨層變更、執行緒、打包，或會改變預設聲音的調整。
  錯字與範圍明確的修正直接送 PR 即可。
- 看 [目前狀態](docs/CURRENT_STATUS.md) 確認現在的優先順序。
- 用 [ARCHITECTURE.md](ARCHITECTURE.md) 的「目錄與責任索引」找到該改的檔案。
- 讀 [AGENTS.md](AGENTS.md) 的「不變量」。它雖然是寫給程式協作 agent 的，對人一樣適用；
  破壞其中幾條會直接壞掉，而且測試不一定抓得到。改介面另外讀
  [QML 規則](src/aurora/qml/AGENTS.md)。

看起來奇怪的寫法，旁邊的註解多半寫了原因，請先讀註解再改。

## 驗證

依改動範圍挑檢查，不必每次全跑。對照表在 [AGENTS.md](AGENTS.md) 的「依變更類型選 gate」，
指令（含 macOS 的 mypy 寫法）在 [README](README.md) 的「品質檢查」。

- 沒有音訊裝置的環境用 `uv run pytest -m "not audio"`。
- Python 的檢查完全不看 QML，改介面一定要跑 `--validate-qml`。它只證明載得起來，
  外觀仍要自己看過。
- 可重現的 bug 修正請附回歸測試。
- 不要在自己平常使用的電腦上跑 `packaging/install.ps1` 來測試，它會真的安裝並寫入登錄檔。

## 送出 PR

1. 從最新的 `main` 開分支，一個 PR 只做一件事。順便發現的其他問題另開 issue。
2. 依 PR 範本填寫。跑了什麼就寫什麼，沒做的實機或聽感驗證要明講，不要勾選。
3. `Windows` 與 `macOS` 兩個 CI 檢查都要通過，分支要與 `main` 同步，審查討論要全部解決。

兩個平台的檢查都不能省，因為多數人手上只有其中一種系統，CI 是防止互相弄壞的主要防線。

### 改到聲音時

量測數字變好不等於比較好聽。請分開寫客觀量測與聽感，聽感要說明幾個人、哪些曲目、
音量有沒有對齊、是不是盲聽。沒有做聽測就直接寫沒有。

### 風格

- 文件與註解用繁體中文；註解寫「為什麼這樣做」，不要重述程式碼。
- 使用者看得到的文字放 `src/aurora/qml/Aurora/Strings.qml`，音訊數值常數放
  `src/aurora/core/constants.py`。
- 新增相依套件前先開 issue。授權必須與 GPL-3.0 相容，也會影響打包大小。

## 授權

本專案採 [GPL-3.0](LICENSE)。送出貢獻即表示你有權提供這些內容，並同意以同樣的授權釋出。
請勿提交歌曲、來源不明的 HRTF 資料集或其他沒有散布權的素材。
