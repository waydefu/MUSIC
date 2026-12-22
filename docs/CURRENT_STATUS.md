# Novahusk 目前狀態

更新：2026-12-22
本頁是**專案目前狀態與下一步的唯一權威入口**。歷史設計、實驗過程與舊交接保留在 `PROJECT_PLAN.md`；需要知道「現在做到哪、接下來做什麼」時，以本頁為準。

## 路線（2026-12-22 定案）

- **願景**：強大好用的開源軟體；公開給一般人下載，也是作品集。沉浸、誠實、空間音效三者兼具。
- **改名**：對外名稱由「AURORA 極光播放器」改為 **Novahusk 星骸**（撞名）。內部套件名 `aurora` 沿用。
- **順序**：① 0.3.0 止血版 → ② 簡體中文與英文介面 → ③ 其餘功能（曲號排序、媒體鍵、無縫播放等）與 R3。

## 目前基線

- 2026-11-29 稽核固定基線：`main` @ `6ed0c32`（PR #58）；稽核文件 PR #62 已合併至 `98c49b4`。2026-11-30 的功能修補從該合併 SHA 開始，與前一輪文件稽核分列。
- 正式 Release：`v0.2.0`；main 已領先正式版，尚未發布新安裝包
- GitHub 治理：`main` 已啟用 `Protect main` ruleset
  - 必須經 Pull Request
  - required checks：`Windows`、`macOS`；`Dependency audit` 工作流有執行但尚不是 required check（2026-11-29 實查）
  - 必須與最新 main 同步
  - unresolved review conversation 不可合併
  - 禁止 force push、禁止刪除
  - 既有保護規則不變；本輪實查未見 tag ruleset
- QML gate：`--validate-qml` 遇到 QML runtime warning / binding error 會失敗；PR #44 已消除先前 macOS offscreen 的 `motion == null` TypeError 與 signal-handler deprecation

## 最新自動化品質基準

2026-11-30 修補分支的 Linux locked 整合結果：**773 passed / 2 skipped /
3 audio deselected**、core/audio branch-enabled coverage **92%**；Ruff、macOS-style mypy、
QML offscreen、原 keyboard gate、新 production Main interaction gate、QSB parity、
`uv audit --frozen` 全部通過。此為**非正式支援平台的整合證據**，
不是 Windows/macOS 最新修補 SHA 的驗收；跨平台結果必須另查 PR Actions。
詳情見 [2026-11-30 修復與治理複審](REMEDIATION_2026-11-30.md)。

以下保留較舊的 Windows/macOS 正式 CI 基準，避免把舊版的雙平台綠燈
誤標成新修補的成功：

2026-11-24，PR #58 最終 head `6995971` 的 [CI](https://github.com/waydefu/MUSIC/actions/runs/45347376210)（與合併 SHA 分列）：

| Gate | Windows | macOS |
|---|---:|---:|
| Ruff | PASS | PASS |
| mypy | 47 source files / 0 errors | 42 source files / 0 errors |
| pytest | 695 passed / 2 skipped / 3 deselected | 671 passed / 1 skipped / 3 deselected |
| QML offscreen | PASS | PASS |
| Frozen bundle | PASS（實跑） | PASS（實跑） |
| Core/audio branch-enabled coverage | 93% | 93% |
| QML keyboard gate | PASS | PASS |

封裝 gate 會在真正的 Windows EXE / macOS app bundle 中驗 QML、平台 adapter、必要內容與禁止的贅重依賴；installer、乾淨機 cold-start、實際出聲、GUI 外觀、callback 權威效能與主觀自然度仍需實機／人工證據。

## 音訊與自然度主線

### 已完成

- R0：可重現自然度 baseline、manifest、離線 renderer
- R1-A：初始音量／mute 正確
- R1-B：DSP graph transactional output / failure fallback
- R1-C：EQ immutable publication / block-consistent snapshot
- R1-D：Analyzer RingBuffer consistent snapshot
- R2 客觀診斷：LUFS、true peak、頻帶能量、correlation / IACC、完整 limiter gain envelope
- C estimator 研究：已重新校準 covariance anisotropy、真實 direct fraction 與 Wiener/MMSE 輸出的關係
- E 聲學回歸：octave-band early/late IACC、IACC_E3、HRTF ILD preservation

### 最新聽測證據

Issue #43（單一聽者、單一曲目，屬 MANUAL-VERIFICATION-REQUIRED）目前支持：

1. **自然度下降的主要嫌疑是 SpatialUpmix 升混本身**，不是 limiter，也不是 early reflections。
2. early reflections 單獨使用沒有顯示穩定傷害；兩輪對「是否優於原曲」結果不一致，因此仍不能下結論。
3. depth 會明顯增加 limiter 壓力，但移除 depth **沒有改善自然度**；不能用 gain reduction 大小直接代理聽感。
4. 強度與自然度不是單調關係；「只有 100% 才失真」不是目前證據支持的描述。

限制：目前只有 Paperman 的單人聽測；第二輪是 RMS 對齊而非 LUFS；缺少重複刺激與跨曲風驗證。

## 現在的下一步

### P0 — 0.3.0 止血版

v0.2.0 的「安裝.bat」在繁體中文 Windows 上執行不起來（見 `tests/test_version.py` 的說明），
所以要盡快換掉公開下載的那一份。**只收下列項目，新功能不進這一版：**

- 改名，並接手舊版的設定、播放清單、匯入的 HRTF、檔案關聯與舊安裝
- 「無損」改稱「無損容器」，不再標成實測；README 拿掉做不到的宣稱並列出不支援項目
- 空間音效標成實驗性
- 發行檔附第三方授權清單；README 寫明未簽章與 SHA256 核對方式
- 隨機播放漏歌的修正，以及 main 上累積的修正

**發版前必須由人完成**（MANUAL-VERIFICATION-REQUIRED，任一項沒過就不發）：

- 乾淨的繁體中文 Windows：解壓縮 → 安裝 → 冷啟動 → 播放出聲 → 解除安裝
- 裝有 0.2.0 的機器直接升級：播放清單還在、舊版已移除、原本的預設播放器選擇仍會開啟
- 藍牙耳機實際出聲與音質面板顯示
- 既有 `v0.2.0` 的附件**不替換**，只在發行頁加註問題並指向新版

### 稽核與修補紀錄

2026-11-29 六組技術稽核：[完整綜合報告與六個專題](audit-2026-11-29/README.md)；
2026-11-30 [X01–X14 修補、負面測試與六組交叉複審](REMEDIATION_2026-11-30.md)。
Linux 測試、聲學 oracle 與研究工具的修補不等於可主張真實耳機自然度已改善。

**下一步**：以 PR 最新提交的雙平台必要 CI／frozen bundle 結果決定程式碼是否可合併；
正式發版以上面 P0 的人工項目為準；預設空間音效調整及主觀自然度結論維持 HOLD。需另以乾淨機安裝／回滾、
實機輸出裝置與 codec、render/GPU 行為、callback deadline 及跨曲風盲聽補足證據。
遠端 `Dependency audit` required check 與 tag ruleset 尚未設定，工作流已先將稽核
加入兩個現有 required OS jobs 以免 fail-open，仍須管理員核對遠端設定。

### P1（止血版與多語介面之後）— R3 單因子拆解 SpatialUpmix

先做**實驗能力與候選，不直接改產品預設**：

- decomposition only
- ambience / surround contribution only
- HRTF renderer only
- decomposition + HRTF
- makeup off / fixed makeup
- current full chain 對照

輸出要求：

- 同來源、同時間範圍、同 STFT context
- loudness-matched
- blind ID / answer manifest 分離
- 同一候選可重複出現，用來估計單一聽者一致性
- 同時保存 LUFS / TP / 頻帶 / IACC 等描述量，但不把任何單一指標當自然度分數

退出條件：先定位造成自然度下降的因素，再設計 75–100% 候選；不得直接把 100% 偷偷映射成舊 60%。

### P2 — 有證據才進

- C：direct / ambient estimator runtime 參數或公式修改
- D：響度補償與 headroom
- F：Dense HRTF / phantom rendering
- G：room / BRIR / image-source / late reverb
- I：headphone EQ、個人 HRTF、head tracking 等個人化

F/G 目前不是下一步。只有 R3 後仍證明有定位／外部化／房間線索缺口才進。

## R3 離線工具執行方式（候選，不代表聽感改善）

`tools/probe_naturalness.py --matrix r3 --seed 314159` 搭配既有來源、時間段、
profile、輸出路徑參數可產生單因子診斷矩陣。保留舊 baseline 模式；R3 增加
depth 驅動的 decomposition、僅環境聲加寬、乾訊號 HRTF、decomposition + HRTF、
無 adaptive makeup 的 Spatial 與完整級聯，並重複乾訊號及 100% 完整級聯。
固定 makeup 在等 LUFS 交付時會被整段增益抵銷，故使用 unity 作對照。
R3 不是獨立聲源分離評分，不把單一指標當自然度結論；需另行完成跨曲風盲聽。

## 11/24 稽核修正（PR #58，已合併至 6ed0c32）

- 離線解碼首段、設定與 HRTF 異常資料、FFT 工作區重用、音訊回呼邊界 reset、
  介面鍵盤焦點與 HRTF 降級提示、case-sensitive 路徑修正。
- 舊 CI 基線不等同新提交；以 PR 最新 SHA 的 Windows/macOS、Dependency audit
  與 frozen bundle 結果作驗收。
- uv 同步鎖定、uv 版本固定，新增鎖檔漏洞稽核；不因更新失敗忽略 PySide6。
- 首次 audit 發現 GHSA-xmj3-9gf7-h52w（setuptools 84.0.0），鎖檔定向升級至 84.1.0；
  以 locked sync、audit 和雙平台封裝驗證修補，不豁免 advisory。
- Dependabot uv 日誌的 `dependency_file_content_not_changed` 與上游 #14119 一致：
  將 manifest 的 `PySide6` 正規化為鎖檔的 `pyside6`，保留精確版本；明確使用
  application 的 `increase` 策略。下次 updater 實際成功前仍不宣稱服務已修復。
  上游：https://github.com/dependabot/dependabot-core/issues/14119
- 保留 `PROJECT_PLAN.md` 歷史與章節引用；日常 agent 不需要整檔讀取。
- Spatial / Reflections 的 amount、HRTF kernels 以同一 graph block 快照發布；
  測試注入兩級間的 UI 更新，確認不混合新舊控制。
- 反射 overlap-save FFT 與 Spatial covariance/cumsum 重用工作區；隨機分塊、
  取樣率、雙耳模式與精確 bypass 的固定種子生成式測試，新增 branch coverage gate。
- UI 鍵盤 smoke gate：真實 IconButton 以 Space/Return 各觸發一次，停用時不觸發；
  不當成 pixel-level 視覺回歸或實機協助工具驗收。
- 仍需獨立驗收：延遲對齊交叉淡化、剩餘 callback
  配置量測、視覺基準、tag ruleset 管理權限、
  R3 跨曲風盲測、實機 deadline／安裝器。Rust 遷移待實測瓶頸決定，不能當作音質改善。

## 目前仍需人工／特定環境

- WH-1000XM4 實際 A/B 與主觀評分
- 固定 ANC / Ambient / Windows enhancements / endpoint 的聽測條件
- Windows `tools/bench_callback.py --device` 權威 callback 效能
- Windows installer / cold start / 真實裝置出聲
- GUI 外觀與動效驗收

## 文件權威關係

| 問題 | 權威來源 |
|---|---|
| 現在做到哪、下一步是什麼 | **本檔 `docs/CURRENT_STATUS.md`** |
| 自然度實驗設計與 gate | `docs/AUDIO_NATURALNESS_PLAN.md` |
| 200-source 外部研究與方法論 | `docs/AURORA_AUDIO_RESEARCH_200.md` |
| 歷史設計、舊 benchmark、決策演進 | `PROJECT_PLAN.md` |
| 模組與資料流 | `ARCHITECTURE.md` |
| 使用／安裝／建置／品質基準 | `README.md` |
| Agent 不變量與驗證契約 | `AGENTS.md` |

若歷史文件中的「下一步」與本頁衝突，**以本頁為準**；若程式碼／CI 的實際行為與文件衝突，先把它當 drift 調查，不要自行假定文件或程式其中一方一定正確。
