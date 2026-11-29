# AURORA 2026-11-30 技術稽核修復與治理複審

本頁是 [2026-11-29 六組稽核](audit-2026-11-29/README.md) 的**修補記錄**，
不回寫前一輪固定 SHA 的稽核證據。修補分支由六組專項代理分工，主審整合；
修復後按不同責任領域**交叉複審**，不把作者自己的測試視為獨立驗證。

## 裁決範圍

- **程式碼合併條件**：Linux 鎖定依賴的完整非實機 gate、跨專項複審、
  GitHub Windows/macOS required jobs 與相應 frozen bundle gate 通過，無未解 P0/P1。
- **正式發版仍 HOLD**：乾淨 Windows 安裝／解除安裝／回滾、實際音訊裝置、
  Bluetooth codec、Windows/macOS GUI 外觀與動效、實體 callback deadline、
  真實耳機 HRTF 與跨曲風盲聽無法由 Linux offscreen／hosted CI 代替。
- 未更動產品的預設空間化強度；修補量測與 R3 聽測工具不代表自然度已改善。

## 稽核工作包與修補內容

| 稽核 ID | 實作與防護 | 性質 |
|---|---|---|
| X01 | 解碼後有限 PCM 契約、分析器與 DSP 對非有限數值隔離、異常事件可追蹤 | 播放安全 |
| X02 | 明確 transport state；載入、seek、EOF、重播、輸出格式與關閉失敗的狀態恢復；UI 歌詞／曲目身份同步 | 播放正確性 |
| X03 | 分析器單一有界環狀來源、callback 非阻塞更新、丟失視覺資料計數 | 即時邊界 |
| X04 | DSP 預熱、延遲／尾音分離、完整原生請求的短 EOF 接續、hard bypass／seek 的歷史清除、低取樣率 Nyquist 限制 | 音訊連續性 |
| X05 | HRTF 有效聲道及 Nyquist 驗證、PCM32／IEEE float WAV 格式感知匯入 | HRTF 正確性 |
| X06 | 以精確檔案路徑／奈秒時間／裝置身分驗證快取，schema v3；穩定歌曲身份還原與 O(1) 舊鍵清理 | 資料一致性 |
| X07 | 設定、快取、歌詞、封面等壞資料與大小上限、原子寫入、背景 metadata 有界更新 | 健壯性 |
| X08 | 無效 A/B overlap 拒絕、R3 私有答案與 listener ZIP 分離、重複刺激及輸出檢查 | 研究可信度 |
| X09 | Windows COM 初始化／釋放配對、WAVEFORMATEXTENSIBLE、保守 Bluetooth transport/codec 不確定性 | 平台正確性 |
| X10 | 迷你視窗幾何／panel、鍵盤焦點與滑桿操作、實際 Main.qml offscreen 互動驗證 | GUI 可用性 |
| X11 | 頻譜分聲道功率避免反相相消、削波強度／持續性統計、沒有證據不推斷轉檔來源或五星 | 回報可信度 |
| X12 | benchmark 以請求框數計算 deadline、離線 callback 樣本量與逾時紀錄；實體裝置量測另待 | 效能量測 |
| X13 | 真實 frame event 與 reduced-motion、panel 休眠、toast／QML 互動 gate | GUI 效能 |
| X14 | required OS job 內 fail-closed 依賴稽核、雙平台對稱 frozen 觸發、QSB 一致性、ZIP 完整驗證與原子發布、安裝回滾 | 交付治理 |
| X15 | 密集 HRTF、BRIR、Rust 重寫與預設修改均未因稽核自動上馬 | 研究候選 HOLD |

## 獨立交叉複審發現與回歸證據

交叉複審有揭露原始修補版仍存在的實際問題，且修正時增加故障注入／
逐樣本 oracle，而非放鬆 assertion：

1. **Engine → DSP（效能與 DSP 複審）**：最後一包只有 320 frames、裝置要求
   1024 frames、DSP 延遲 72 frames 時，原生補零曾把最後 impulse 從預期的
   index 391 推到 index 1095；改為在同一原生請求接上 DSP drain，獨立驗證
   impulse 回到 index 391。
2. **DSP → 測試（狀態快照複審）**：EQ 的 FIR 尾音在換歌 `graph.reset()` 或硬旁路
   重新啟用後曾洩漏至全零新區塊；加入 stopped-thread 重發布與 callback 自有歷史
   reset，兩條反例均驗證沒有舊尾音。
3. **效能 → 架構（資料量複審）**：新 cache 的舊 revision 清理原先會對每首歌
   線性掃描整庫，累計 O(N²)；改路徑索引，新增 10,000 筆更新的有界成本測試。
4. **架構 → 測試（量測與安全複審）**：反相雙聲道的 AB latency、全未知條件的
   品質評級、listener 封包中的符號連結，均列入負面測試及修正。
5. **UI → 治理（發行複審）**：安裝失敗除了程式檔案，還需處理捷徑、檔案關聯與
   HKCU 卸載資訊的半成品／回滾；不在開發機直接執行安裝腳本。
6. **治理 → UI（平台與執行緒複審）**：`frameSwapped` 的 Qt queued receiver
   需註冊 `@Slot`；真實 D3D11／Metal 呈現與裝置事件仍屬人工驗收。

## 自動化驗證（本機鎖定環境，Linux，非正式支援平台）

以下是修補中的跨領域整合 gate；最終 PR 最新 SHA 的 Windows/macOS 結果
應以 GitHub Actions 為準，不得把下列數字寫成雙平台已驗收。

| Gate | 證據 |
|---|---|
| `uv sync --locked --dev`、測試素材生成 | PASS（九項非空素材） |
| `ruff check .`、`git diff --check` | PASS |
| `mypy --exclude platform_win --follow-imports=silent` | PASS，42 source files |
| `coverage run --branch -m pytest -m 'not audio' -rs` | PASS，**773 passed / 2 skipped / 3 deselected**（最終整合提交前） |
| core/audio branch-enabled coverage | PASS，**92%**（gate ≥80%） |
| QML `aurora --validate-qml` | PASS，offscreen |
| 原有 QML keyboard gate＋新增 production Main interaction gate | PASS，offscreen |
| QSB source ↔ binary parity | PASS，2 shaders |
| `uv audit --frozen` | PASS，31 packages 無已知回報漏洞；不保證不存在未知漏洞 |

Windows 端點／安裝屬平台硬體與外部狀態，不因 Linux mock 測試或
CI bundle 內的 offscreen QML 驗證就標為 VERIFIED。

## 遠端治理界線

截至本次實查，GitHub `main` 的 required checks 為 `Windows` 與 `macOS`；
`Dependency audit` 工作雖已執行，**尚未列為遠端 required check**，tag ruleset
也尚未設定。為避免保護規則尚未更新造成漏洞，本次把相同的 `uv audit --frozen`
直接放進兩個已 required 的 OS jobs，稽核失敗會讓它們失敗。

這**不是**已修改 GitHub ruleset 的宣稱。遠端 required check 清單、
tag 保護及規則管理員實際設定仍要在 GitHub repository settings 驗證／補強。
現有工作流已限制最小權限並固定外部 action SHA；正式發行仍須獨立做
乾淨機、回滾與裝置測試。
