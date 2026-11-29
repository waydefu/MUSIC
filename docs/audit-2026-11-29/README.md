# AURORA 2026-11-29 全技術研究與專業稽核

## 1. 裁決摘要

**GO：開發、修復與離線研究；HOLD：宣稱全面穩定、正式發版或更改空間音效預設值。**

本報告是鎖定 commit 的技術審查，不是正式發行驗收、音質認證、安全認證或硬體效能跑分。目標是在既有 PR #58 稽核修補上繼續找到真正的功能邊界、聲學誤差、研究方法、即時效能與交付問題；不把「全部測試綠燈」當作結案，也不為追求新技術而擅自重寫引擎。

- 受審倉庫：waydefu/MUSIC，AURORA 極光播放器。
- 固定基線：[6ed0c321395f3f0e90140f6946e8224b9ffbd17c](https://github.com/waydefu/MUSIC/commit/6ed0c321395f3f0e90140f6946e8224b9ffbd17c)，2026-11-24 合併 PR #58；基線 tree d71d88d3926a952fc104aa335eb0cc733e826c7c。
- 範圍：159 tracked files，含 97 Python、23 QML、2 GLSL 來源、2 qsb 產物、雙平台原生介面、35 個測試檔、15 項工具、封裝、工作流、設定與文件。此為技術族群及高風險路徑審查，不宣稱逐行完整形式驗證；二進位圖示／qsb 之外觀與驅動渲染需另驗。
- 六位專業審查者分工，主審負責固定快照、安裝鎖定相依、整體測試、重複議題合併、優先序與發布。各專題附 10 輪研究記錄及實際跨審查交換；「10 輪」是每位審查迭代數，不把獨立驗證冒充十輪逐次雙向對話。實際跨審查互相驗證包含 DSP↔測試、效能↔架構、UI↔治理，並針對其他交界交換證據。
- 本 PR 僅新增稽核文件並校正狀態入口／README 基準，不修改播放邏輯、DSP 預設、相依鎖檔、UI 或發行設定。

## 2. 六個技術專題

| 審查組 | 責任與證據 |
|---|---|
| A — 聲學與 DSP | [DSP、HRTF、空間上混、EQ、反射與限幅](dsp.md) |
| B — 即時引擎與效能 | [miniaudio、callback、生命週期、並行與 Rust 評估](performance.md) |
| C — 架構與資料正確性 | [播放狀態、音樂庫、快取、設定、歌詞、執行緒](architecture.md) |
| D — 驗證與自然度研究 | [量測、R3、ABX、測試與 CI 覆蓋](testing.md) |
| E — Qt Quick 與 UI | [操作、無障礙、視窗模式、動效、GPU 與著色器](ui.md) |
| F — 平台與工程治理 | [Windows、macOS、依賴、封裝、發布、治理](governance.md) |

### 證據等級與風險

沿用根目錄 agent 規範：VERIFIED 指實際執行並附輸出（成功證明、或缺陷重現均需說明）；CODE-ONLY 指程式推理／文件核對；MANUAL-VERIFICATION-REQUIRED 指需實機外觀、出聲、硬體端點、安裝或聽感；BLOCKED 指缺少前置條件。故障注入是邊界行為證據，不是已在使用者裝置發生的事故。

- P0：已證實可造成關鍵災難性後果；本輪不因靜態懷疑直接指定 P0。
- P1：阻擋相應能力結案，影響播放、音訊完整性、持久資料或研究可信度。
- P2：品質、相容性、效能、操作與工程治理改善；按風險逐步進。
- P3：長期研究或低影響清理。各專題的細分優先級供實作參考；下表以整體風險排序。

## 3. 基準驗證

執行環境 Linux x86_64（非正式支援平台），CPython 3.11.18、uv 0.13.9、NumPy 2.4.6、miniaudio 1.71、PySide6 6.11.1、FFmpeg 7.1.5。使用原始 uv.lock、`uv sync --locked --dev`；沒有升級依賴、改 gate 或修改測試。九項 fixture 均生成且非空。

| Gate | 實測結果 |
|---|---|
| locked sync | PASS，28 套件安裝 |
| 產生測試音訊 | PASS，9 個非空素材 |
| Ruff | PASS，All checks passed |
| mypy（排除 Windows 專屬模組，其餘同 macOS gate） | PASS，42 source files |
| pytest，排除真音訊裝置 | PASS，670 passed / 2 skipped / 3 deselected，13.48 秒 |
| 核心／音訊 branch-enabled coverage | PASS，93%，2879 statements / 140 missed / 602 branches / 99 partial |
| QML offscreen | PASS，未知平台 adapter（預期 Linux 降級） |
| QML keyboard interaction | PASS，只有既有 smoke 場景 |
| uv audit --frozen | PASS，31 packages 沒有回報已知漏洞或不利狀態；不保證無未知漏洞 |

重現自倉庫根目錄執行：

```sh
uv sync --locked --dev
PYTHONUTF8=1 uv run --locked python tools/make_test_audio.py
uv run --locked ruff check .
uv run --locked mypy --exclude platform_win --follow-imports=silent
QT_QPA_PLATFORM=offscreen uv run --locked coverage run --branch --source=aurora -m pytest -m "not audio" -rs
uv run --locked coverage report --include="*/core/*,*/audio/*" --show-missing --fail-under=80
QT_QPA_PLATFORM=offscreen uv run --locked aurora --validate-qml
QT_QPA_PLATFORM=offscreen uv run --locked python tools/check_qml_interactions.py
uv audit --frozen
```

Linux skip 為 Windows Core Audio 與 macOS Core Audio 專屬案例；三項 audio deselected 是刻意排除實機，不能稱為全裝置通過。

PR #58 的 [Actions run 45347376210](https://github.com/waydefu/MUSIC/actions/runs/45347376210) 對 PR head 6995971（**不同於合併 SHA**）的歷史驗證：Windows 695 passed / 2 skipped / 3 deselected，macOS 671 passed / 1 skipped / 3 deselected，兩者 coverage 93%，Dependency audit、QML keyboard 與雙平台 frozen bundle steps 成功。此證據與本輪 Linux 基線分列，不把它冒充本輪 Windows/macOS 實測。正式 Release v0.2.0 與 main 存在差距。

## 4. 跨專題去重後的優先實作清單

| ID | 優先 | 風險與核心方案 | 主要專題 |
|---|---|---|---|
| X01 | P1 | 解碼→分析→DSP 邊界有限值契約：NaN/Inf 可穿過 float PCM、污染分析與 DSP。有限資料保持原 bypass，異常明確處理；故障降級不應輸出未檢查的非有限資料。 | A/B/D |
| X02 | P1 | 傳輸狀態一致：stop / clear / remove / library switch / EOF / seek / play / output change / decode failure 不可以留下舊 path、閉合 generator、錯誤 playing 或舊歌詞；高取樣率 decoder capacity 不應直接使回呼中止。建立明確 state transition 及原子 commit/rollback，並測 signal 與故障注入。 | B/C/E |
| X03 | P1 | callback 不得等待 UI：分析 ring buffer 在 writer 與 reader 共用阻塞鎖，與架構契約不符。改有界 SPSC／非阻塞快照，允許丟視覺更新但不丟播放樣本；測競爭、cursor gap、wrap、UI stall。 | B/C/D |
| X04 | P1 | 音訊連續性：STFT 起點 warm-up fade（既有設計限制，非新回歸）、尾段只依 latency 沖零、硬 bypass 可復活歷史；分離演算法 delay、flush/drain 與聲學尾巴，跨延遲過渡使用對齊淡化並驗 sample conservation；低取樣率的 EQ／反射 Nyquist 約束需明確。 | A/B/D |
| X05 | P1 | HRTF 輸入驗證與重取樣：拒絕關鍵聲道無有效能量的 profile；修正 WAV import 32-bit PCM/float 判別；檢查偶奇 Nyquist 配對、FIR transfer gain、ITD/ILD，避免以絕對振幅任意正規化導致聽感混淆。 | A/D |
| X06 | P1 | 曲目 identity 與 cache：case-sensitive path、mtime 精度、資料 schema、移失歌曲後 numeric index 會造成錯歌或 stale data。以平台／實際檔案語義區分身份、精細裝置時間和合法型別，還原以穩定 key。 | C |
| X07 | P1 | 健壯持久化／錯誤回報：不合法的設定、快取或 LRC 不能讓 UI 啟動失敗或錯讀。版本 schema、欄位驗證、fallback、不可寫資料夾與惡意／極端檔案負面案例。 | C/E/F |
| X08 | P1 | R3 測驗可信度：AB level-matched 對靜音／空 overlap 錯報、答案與盲測檔同目錄、需要可重現且真正分離封包；用量測只描述刺激，主觀需跨曲風盲聽。 | A/D |
| X09 | P1 | 原生端點正確性：COM 初始化與清理配對、WAVEFORMATEXTENSIBLE valid bits／GUID、Bluetooth transport 與 codec 未知應保留 unknown/inferred，不把推導當測量。 | F/D |
| X10 | P1 | UI 狀態與鍵盤可達性：迷你模式還原尺寸／面板失真、負座標及小螢幕、全域 Space 攔截按鈕；以真 Main.qml 事件、視窗切換、不同 DPI／multi-monitor 驗證。 | E/C/D |
| X11 | P1 | 品質分析非唯一性：原生低頻寬素材可被推斷為轉檔；區分 measured cutoff 與 inferred source，取消無證據的 codec/品質等級保證；雙聲道反相高頻被 mono fold 消除，以及連續超幅 clipping 被「一次事件」掩蓋均有離線重現。使用每聲道功率與 hot-frame fraction／最大持續時間、已知真值 corpus。 | D/F |
| X12 | P2 | 真正的 callback 預算：目前 benchmark 未涵蓋 decoder、真實逐 block deadline、競爭等待；高取樣率和短 block 需覆蓋，先用 profiler 鎖定熱點才決定 native。 | B/A |
| X13 | P2 | GPU / UI 降耗與動效：fps auto-degrade 需真 frame event；尊重 reduce-motion、隱藏面板休眠及 shader/高 DPI 狀態；toast 佇列、fade input gating、文字格式安全亦需真元件測試。 | E |
| X14 | P2（發版 gate P1） | CI／交付：更新狀態證據，實際 ruleset 只要求 Windows、macOS 而非 Dependency audit，另缺 tag ruleset；確認 check source、打包觸發對稱、完整 release verifier（目前只驗名稱，空內容 ZIP 可通過）／乾淨機 install smoke，鎖檔與升級 PR 分開處理。 | F/D |
| X15 | P3 | 更密 HRTF、BRIR、room、個人化、head tracking、Rust DSP 只在實驗或量測證明需求後立案，不預設它們改善音質。 | A/B/D |

**不能把表格相加成缺陷總數**：一個根因可影響多模組且各專題有較多細項；以上是合併後工作包。專題中列為候選、推測或實機需求者，不能升格成已證實 bug。

### 4.1 主審額外重現：HRTF WAV 格式誤讀

VERIFIED，鎖定 CPython 3.11.18。`tools/import_hrtf.py` L84–107 以 sample width=4 假設 float32；但 Python 3.11 的 wave 模組拒絕 IEEE-float WAVE format tag 3。標準 32-bit 整數 PCM 反而被解釋成 float bits。

隔離測試用標準函式庫 wave 產生兩框立體聲 int32 PCM，樣本 1073741824、−1073741824、2147483647、−2147483648，實測匯入函式回傳 L=[2, NaN]、R=[−2, −0]，本應約 L=[0.5,1]、R=[−0.5,−1]。另以 RIFF/WAVE tag 3 封裝合法浮點 0.5、−0.5、0.9、−0.9，得到 wave.Error: unknown format: 3。

驗收：檔案格式／bits 依 header 明確分支，PCM16/24/32 與 IEEE float32 各有真值；支援的 extensible GUID 明列，不支援則清楚拒絕，不使用猜測；驗證每聲道 finite、非零、採樣率與 profile 證據。相關工具與 runtime HRTF gate 見 [DSP 報告](dsp.md)。

## 5. 推薦工程順序與退出條件

| 批次 | 先做什麼 | 退出條件 |
|---|---|---|
| R1.1 | X01、X02：有限 PCM 與 engine/controller 狀態機；負面測試先紅再綠 | 不留舊曲身份；異常可觀測；播放／seek／EOF／清單切換故障注入；正常 finite bypass 保持契約 |
| R1.2 | X03、X04、X05：callback ownership、flush、轉場、HRTF profile | 分塊、起始、seek、EOF、rate、bypass、過渡的 deterministic impulse／tone／random tests；裝置 callback 長測另立 gate |
| R1.3 | X06、X07、X09、X10、X11：資料、平台與 UI 正確性 | schema、實檔真值、case-sensitive、Windows/macOS mock+真機、真 QML smoke 擴充；無假影響推定 |
| R3.1 | X08 研究工具改良；保持產品參數不動 | listener package 與 private answer manifest 分離、重複刺激一致、export LUFS/TP 重新量、輸入無效拒絕 |
| R3.2 | 依既有自然度計畫做 XM4 有線開機的跨曲風、固定設定、重複盲聽 | 判清 decomposition、renderer、ambience、makeup 各自作用；保住 50–60% anchor，未完成不得宣稱 100% 改善 |
| R4 | X12–X14 及測得的效能瓶頸 | 真裝置五次可重現 p50/p95/p99/deadline miss、熱穩態／壓力；兩平台 CI、封裝、安裝／卸載／冷啟動與 GUI evidence |
| R5 | X15 乃至平台／聲學能力擴張 | 僅在實驗及成本分析支持時開始；另立 ADR、小 PR、legacy rollback、客觀與盲聽 gates |

依賴關係：X02/X03 可分工，但需共同定義 engine owner、snapshot 與 UI transition；X04/X05 修正後再生成 R3 baseline，避免把邊界錯誤誤認成演算法聽感。X08 可先進行工具層修正；Windows/macOS device tests 可與離線研究平行。每項修補不跨越 agent 不變量，不以更鬆的 assertions 換綠燈。

## 6. 技術研究判斷

- 既有 Python/NumPy、Qt 主執行緒與 immutable publication 分層有明確責任，暫不整體改寫。Rust 候選限 profile 證實的純數值熱點或原生 callback 通道；不能保證更自然或零 latency。先建立固定 buffer 所有權、跨 FFI ABI/API、版本與錯誤契約，保留 Python oracle 做逐樣本對照。
- FFT/HRTF/反射研究以有限訊號及已知 FIR transfer function 為基準；測窗和 overlap 的完整性、frame accounting、延遲及暫態而非只測穩態。
- 參考 [SciPy Fourier resample](https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.resample.html) 的未配對頻率 bin 特例；HRIR 為 FIR，oracle 需釐清 transfer gain/impulse area，不直接當一般 PCM waveform。
- 參考 [PortAudio callback discipline](https://portaudio.com/docs/v19-doxydocs/writing_a_callback.html) 的 bounded callback 原則（跨音訊 API 的工程參考，不代表 miniaudio 與它 API 相同）；測量事件必須包含真 callback 與對方負載。
- 響度與真峰值採 [ITU-R BS.1770-5](https://www.itu.int/rec/R-REC-BS.1770-5-202311-I/en) 為量測契約；微小音質感知測試借鑑 [ITU-R BS.1116-3](https://www.itu.int/rec/R-REC-BS.1116-3-201502-I/en) 的雙盲原則。實驗檔 0.1 LU spread 只是工具 gate，非人耳自然度量表；無主觀測驗不做等效性宣稱。
- 使用者個人裝置／原曲仍留本機，禁止把測試歌曲、個人路徑、手動盲聽答案或未授權資料集放入 repo。

## 7. 目前限制

本輪已做固定 SHA 的靜態審查、Linux locked 測試與多個離線／stub／offscreen 重現。Windows/macOS 真端點、Bluetooth codec、音訊 deadline、實際播放、安裝、正式發布後 clean machine、不同 DPI/renderer 外觀、XM4 實際盲聽未執行；標記 MANUAL-VERIFICATION-REQUIRED，而不把 CI 的 frozen-QML success 當作上述能力的替代。尚無 Windows/macOS 新 release 或 Rust 遷移承諾。

本報告不改寫自然度研究歷史：目前仍以 SpatialUpmix 主嫌的有限聽測證據為假設，先修資料與實驗品質，未證明 100% 空間強度自然度可達目標。
