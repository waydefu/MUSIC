# D｜測試、品質量測及科學聽測專業審查

基線：main `6ed0c321395f3f0e90140f6946e8224b9ffbd17c`（PR #58 已合併），2026-11-29。審查僅讀取程式、跑獨立小型探針及合成音源，沒有修改產品程式、測試或正式設定。VERIFIED 指本次指定可重現探針觀察；CODE-ONLY 指原始碼／測試缺口推理；MANUAL-VERIFICATION-REQUIRED 指實機或主觀聽測。遠端 CI 實際結果與本地探針分開記錄。

## 十輪審查與團隊交流

| 輪 | 研究成果與實際交流 |
|---|---|
| 1 | 讀 AGENTS、CURRENT_STATUS、自然度計畫、CI、測試 corpus、測試清單，確認報告不應以舊 #48 數字作新基線。向治理人員核對實際 CI。 |
| 2 | 逐行審查 A/B 對齊與匹配 oracle，發現「無重疊／單邊靜音＝匹配成功」的錯誤；用鎖定 NumPy 實測，通知主代理。 |
| 3 | 審查 R3 消融、上下文、postroll、盲化、量測回驗，實際執行 16 檔 R3 完整 CLI；發現聽者資料夾仍包含答案與帶標籤證據，向主代理及 DSP 人員回報。 |
| 4 | DSP 人員詢問尾巴、PR、bypass、重取樣覆蓋，我回查現有屬性測試及 dummy-delay EOF 測試；提出解析卷積、邊界 impulse、fresh-history oracle；DSP 人員回傳實際失敗數據，我再提出驗收方案。 |
| 5 | 效能人員詢問生命週期及鎖爭用測試，我逐個對照測試並回覆；其後交換 EOF replay、decoder exception、取樣率限制、lock blocking 實測結果，納入狀態機／deadline 驗收矩陣。 |
| 6 | 架構人員確認兩個 player loading test 之外缺乏真正 queue/state 測試，我提出 engine-path、current-item、lyrics、selection、持久化游標一致性矩陣；收到其實際 clear/remove/seek/restore 證據。 |
| 7 | UI 人員要求覆蓋檢查，我指出 smoke harness 強制 focus 不是真 Tab traversal，未載入 production global Shortcut；對方回傳實際 Space 衝突及 mini 還原越界測試結果。 |
| 8 | 對頻譜／音質評級作反例：純音及雙耳反相高頻、過滿刻度 10 秒，確認假無損誤報與 clipping 警告漏報；回報主代理。 |
| 9 | 查 ITU-R BS.1770-5、BS.1116-3、BS.1534-3、BS.2132、EBU Tech 3341、FFmpeg 官方文件，對照 R3 適用性。治理人員確認 #58 最終 CI 覆蓋率與跳過清單，交換 fixture cache、per-module gate 觀察。 |
| 10 | 與 DSP 交換非有限 WAV 正式播放路徑的 repro／測試政策；整合最小阻斷回歸矩陣、獨立 oracle、聽測分組及證據等級，區分程式可立即完成與需實機批准。 |

以上為本代理十輪實際研究、分析和交叉討論記錄；非其他五位每輪表決或一致同意的虛構逐字稿。

## 發現與優先級

### D-01｜P1：A/B oracle 將空白、無效比較當作等響通過（VERIFIED，離線）
- 位置：src/aurora/core/abcompare.py:68–71、185–194、210–229；tests/test_abcompare.py:146–148、198–202。
- `AbResult.level_matched` 單純檢查 RMS delta ≤0.5 dB；無重疊時 frames=0 且採 0.0 RMS delta；任一 RMS 過低也直接寫 0.0 delta，沒有區分兩邊真的靜音、單邊被 DSP 消音、沒有樣本這三種情況。測試只檢查空重疊 frames=0，不檢查其不能充當通過證據。
- 鎖定 Python 3.11 / NumPy 2.4.6 探針：以 1024 框非零 ±0.25 L/R 輸入，processed 全零，`compare(..., latency_frames=0, channels=2)` 回 frames=1024、rms_delta_db=0、peak_delta_db=0、correlation=0、level_matched=True；相同短素材用 latency=9999 回 frames=0 但 level_matched=True。
- 驗收：validity/status 與數值分離（invalid_overlap、one_sided_silence、both_silent/uninformative、nonfinite），不讓空白成為合格；finite、正 channels、最小重疊、原始及補償後 RMS、峰值、gain 上限分列。負面測試必須對舊版失敗；保留合法增益及延遲測試。不要把 RMS helper 當 LUFS 或主觀 ABX。

### D-02｜P1：實際高頻被 L/R 混音消掉而錯判來源；頻譜 cutoff 非來源歷史證據（VERIFIED）
- 路徑：src/aurora/audio/analyzer.py:134–145，src/aurora/core/dsp.py:53–61、208–235、269–319，src/aurora/core/quality.py:96–106、150–154、184–185。
- 測試反例一：440 Hz 0.1 振幅 44.1 kHz 原生無損 PCM，40×8192 框，cutoff=511.41 Hz，判 96 kbps 以下／疑似轉檔 True；48 kHz 同構反例 cutoff=492.19 Hz。天然低頻帶寬材料（人聲、低音、古老母帶、樂器 solo）不是轉碼。tests/test_dsp.py:149–160 的 synthetic classification 正例把截止直接當近乎確證，缺少 lossless negative，tests/test_engine.py:551–584 主要使用寬頻固定 corpus。來源格式與 codec bitrate 已知就勿由 cutoff 反推 kbps 歷史。
- 反例二是真正量測錯誤：44.1 kHz 40×8192 框，L=0.1sin(440Hz)+0.15sin(21300Hz)，R=0.1sin(440Hz)−0.15sin(21300Hz)。單獨 L、R 各量 cutoff=21,371.70 Hz，皆不疑似轉檔；產品使用 L/R mean 後 cutoff=511.41 Hz、estimated_kbps=96、suspected_transcode=True。這是算法的相消，不是來源帶寬不足。
- P1 修正建議：視覺頻譜可保留 mono；音質分析另用每聲道 FFT magnitude/power 聚合再找頻帶；不能拿 vocal-cancel 結果斷言原始音檔。將實測 cutoff 與來源歷史的低信度推論拆為不同 badge；避免低 cutoff 單條件扣星或稱很可能轉檔。明列「內容頻寬／來源取樣率／分析率／是否有足夠寬頻激勵」。更進一步用高頻鄰域持續能量及陡降特徵提出疑似提示，但仍無法推論無損 provenance。
- 驗收：原生 bandlimited noise、人聲型、純音、反相 HF、不同 L/R gain、靜音、極低訊號、44.1/48/96 kHz source、低 rate engine、lossy→FLAC 正控制，輸出 cutoff 對已知聲道能量不受相消影響。記錄混淆矩陣 precision/recall（每類含多個獨立素材，非單一 fixture 的不同切片）；無標準資料不能宣稱特定精度。未知／不充分應顯示未知。

### D-03｜P1：削波警告將連段事件數錯當樣本數（VERIFIED）
- 位置：src/aurora/core/dsp.py:354–393，src/aurora/core/quality.py:40–41、156–157、187–188；tests/test_quality.py:230–252。
- LevelMeter 設計正確地把連續撞頂算作一個事件，但 quality tolerance 用「個位數滿刻度樣本」的原邏輯套在事件數 >8。實測輸入 480,000 個 float32 值 1.25（10 秒 @48k），LevelStats rms=peak=+1.9382 dBFS，clipped_runs=1。完整有線/48k 匹配/無損 report 得 5 星且 warnings=()。滿刻度與實際 >FS 應分離；長時間 clipping 不應因只有一事件而被容忍。
- 驗收：1) 獨立 hot frames count/fraction、longest run、peak>0 dBFS 及 run count；2) 全軌 clipping、單聲道跨塊、交錯聲道 hot、少量短 peak、滿刻度合法 PCM、true intersample peak 分列；3) 10秒 overrange 必警告，正常 0 dBFS 未 clipped 的情形不要硬判；4) 表示來源量測位置在 DSP 前，產品 DSP 後另有 peak/limiter meter，不混為單一「實測音質」。

### D-04｜P1（進入聽測前）：盲化封包答案洩漏及不完整 R3 實驗設計（VERIFIED/CODE-ONLY）
- 位置：tools/probe_naturalness.py:93–109、150–162、805–833、871–895、913–935；tests/test_naturalness_probe.py:329–360。
- 本次跑完整 CLI，非只 monkeypatch loudnorm：

```sh
PYTHONPATH=src:tools .venv/bin/python tools/probe_naturalness.py --in tests/_generated/test.wav --out /tmp/aurora-review-r3-20261129 --start 3 --seconds 2 --rate 48000 --profile synthetic --matrix r3 --seed 314159 --normal-level-diagnostics
```

- Linux 容器合成素材 44.1→48k；14 arms + 2 control duplicates 共 16 WAV。原始共同輸入衰減 -12 dB、各臂整段 limiter reduction 0、交付最大 TP -21.0 dBTP、共同 target -37.29 LUFS、spread=0.05 LU，兩組重複各自 WAV SHA-256 相同。這證明此次工具端到端成功（實際 ffmpeg 24-bit 發檔、回讀）；非真實音樂自然度證據。本次 manifest 記錄可忽略之根目錄 .coverage dirty（由並行主控 CI 探針建立）；所列 core hashes 未變。低響度是合成小信號及共同衰減結果，不是建議用戶提高音量。
- 同一 output directory 有 sample_XX.wav、listener_manifest.json，也有 answer_map.json、含完整 arm 名稱、檔案對應、seed 的 diagnostics.json，選配 `normal_limiter_gain_<arm>.npy`。只「分開 JSON」沒有建立交付隔離，將整資料夾交給聽者即知答案。既有測試只驗固定 seed/order 和重複名稱，沒有 listener-only package invariant、實際整組 LUFS／24-bit gate 的 CI E2E。
- 驗收：建立公開聽者包（opaque random ID WAV、無關 arm 的 metadata、統一長度/格式、評分表）及主持者私有包（seed、映射、gain envelopes、source/commit/hash），兩份獨立目錄／zip；測試公開 zip 無 arm/seed/答案檔名與 JSON 欄位，重複 ID PCM hash 相同但公開不提供 hash 表。私有 seed 用每受試者隨機 seed，到收件與凍結評分後才揭盲；公開包清單亦不要夾帶完整 src path。
- R3 全組 16 項易疲勞，分 2–3 個短組（每組 4–8 arms + 控制，分日交叉順序）。前期篩出 decomposition、ambience、HRTF、makeup 各對照組；第二階段固定必要因素、跨曲風與強度。先分開「可分辨性」ABX 與「偏好／空間目標」評分，ABX 成功不代表音質提升；以配對盲測或 BS.2132 無最佳參考的屬性評估，單一使用者只代表個人。本計畫借鑑標準，不聲稱符合完整 ITU 聽測。

### D-05｜P1：DSP oracle 覆蓋的是一致性而非正確性（CODE-ONLY；DSP 同事另實測缺陷）
- tests/test_dsp_properties.py:13–44 以同一演算法比較 random vs fixed blocks，12000 框、兩個固定 seed、44.1/48/96k、binaural true/false，值得保留；但共通演算法錯誤兩條路同樣通過，無 flush/tail 或獨立預期。47–57 冷 bypass 未驗曾處理訊號後的重啟。
- tests/test_engine.py:176–248 的 `_Delay` 是 dummy；EOF 斷言額外 frame 數與位置，並非真實 EQ／reflection／STFT 沖刷後最後一個非零樣本。src/aurora/audio/engine.py:271–299 混淆 latency 與 tail。DSP 同事鎖定 NumPy 2.4.6 重現：48k/1024塊，neutral Spatial amount=1, depth=0,width=1,surround=0 的 0.25 常值，補償 nominal 2048 延遲後 n=0 為0、512 為0.125、1024 才0.25（Hann 首半窗缺前序 overlap）；reflection latency=0 但 impulse tail 到 n=1360 >1e−8；EQ first band +12 latency=511 tail 到1022；先送 impulse 0.5，hard bypass 10 零塊再解除，輸出舊資料 max0.25。上述由 DSP 人員執行，非本代理另重跑。
- 建立獨立數值 oracle：neutral STFT identity（首幀、末幀、任意 hop 邊界、補零及 delta），reflection tap/IR 直接時域 convolution，EQ zero/dirac 與恢復濾波器已知對稱性，逐階聲道 gain、完整實際 EOF waveform 對長靜音 reference；latency 與 finite tail 單獨申報，播放完成事件須等實際最後非零音訊／有效尾量；不同 blocks 包括 1/7/63/2047/2048/2880/不整除與完全隨機分區。跨 44.1/48/96/192k；不支持的 rate 要明確拒絕（不是降級仍回成功）。
- 另據 DSP 人員後續重現：EarlyReflections amount=1 @48k/256，1536框於 n1000 放0.5雙耳 impulse，binaural=true、20個256框零塊（106.7ms）、切回 stereo，下一空白回呼仍出現舊訊號 max0.030708333。源於 reflections.py:437–472 的兩個獨立凍結 tail；增列 stereo→binaural→stereo 與反向模式切換的零輸入/stale-history regression。
- bypass 中保留或清歷史、重啟 fade、新舊延遲時鐘須先定契約。測試 transient click/靜音不能只找連續數個 near-zero sample；要測訊號一階差分上界、相位/峰值、舊 impulse 洩漏、A→B/B→A latency、音量滑桿 1↔0、EQ enable/disable、HRTF 快速切換。避免以固定測試恰好 mask 真實問題。
- 異常資料：DSP 同事驗得合法 float WAV 含 NaN/Inf → stream_file 照吐出非有限 PCM → 空 graph 實際輸出非有限，Analyzer stats NaN。tests/test_true_peak.py:115–124 僅 limiter standalone sanitizer。新增端到端 float WAV fixture，測 finite output、下一正常 block/track 不帶毒、事件/告警可診斷，finite hard bypass 原樣保留。別只測每個單級但忽略 chain off。

### D-06｜P2：量測工具的正向能力可信，但要補第二 oracle（VERIFIED／CODE-ONLY）
- 良好的獨立 TP：src/aurora/core/acoustics.py:187–203 FFT 內插，不重用 limiter FIR；tests/test_true_peak.py:29–47、79–94、146–166 有絕對 -1 dBTP 與跨取樣率、stress、full chain、8×檢查；仍要加 padding 收斂、具權威參照訊號及 FFmpeg/另一獨立帶限 interpolator，不將 FFT 週期假設下數值等同實際 DAC 或標準認證。
- `tools/probe_naturalness.py` L356–440 的解碼 context 用 output sample-rate seek 及 hop grid 對齊。本次以固定 44.1k WAV，start=5.2s、segments=1s、preroll=2s vs 從曲首完整 decode；44.1/48/96/24k 的截段最大差皆 0，resampled context 前緣有 0.03–0.055 abs 差但經 preroll 消失。已有 same-rate、postroll、hop-grid 收斂測試；未證明 compressed codecs 及多種 EOF/非平穩時間，新增 MP3/OGG/FLAC cross-rate seek 及 lossy priming/gapless 誤差範圍；使用原始材料合法生成、不承諾 bytes equality 跨不同 encoder。
- FFmpeg loudnorm 只讀 input_i/input_tp 丟掉輸出、整段常數衰減、量化後回量、pairwise≤0.1 LU 的設計合理。加入 gated near-absolute-floor、短/靜音、雙階段 clipping、極高 rate、失敗中途的 incomplete export cleanup（暫存後驗證完 atomic rename），使舊的 partial dir 不會冒充完成。
- Provenance 清單 probe_naturalness.py:53–63 未列 src/aurora/core/acoustics.py，卻用其 IACC；manifest 也可能記錄 dirty HEAD，只有明列檔案 hash 被驗證。新增完整輸入依賴與分析 oracle hash、完整 ffprobe/ffmpeg build/version、生成環境及契約版本；將 claim「所列 hashes 不變」與整棵 worktree 不變區分。禁止讀/生成不必要的私密 source path 後對外發佈。

### D-07｜P2：估計器研究、聲學指標不可成為聽感合格線（CODE-ONLY）
- tools/calibrate_spatial_estimator.py:64–113 的 rank-1/isotropic ambience 推導與 Wiener 收縮功率目標分列，比直接以 extracted power 當 source ratio 科學。132–193 的多 seed 校準使用每個 bin / frame 獨立複高斯，和 runtime 50% overlap STFT 的真實 frame/頻帶相關不同。測試只針對模型公式、pure direct、ambient finite bias、理想追蹤時間。
- 下一個實驗：time-domain 生成已知 stems 後以 production STFT 分析，增加 0/25/50/75/100%、多個 panning/ITD/ILD、反相、高/低 SNR、短 transient、兩個方向競爭、非等功率環境聲。每 seed/曲目為獨立單位，報差異 CI、bias/variance、分頻帶、tracking T90 與 source ground-truth；不能直接套 Wishart ideal EWMA null bias 為產品校正。依 R3 查因結果才選候選，保留 legacy anchors。
- IACC、signed correlation、band RMS（probe_naturalness.py:453–489）有明確用途，IACC 取絕對值令反相也可能為1，與自然感／頭外化非單調；現有 test 亦積極守此差異。新增 IACC_E3 時務必標時間窗、參考抵達點、filter group delay及離散 lag resolution；極低能量帶標 unavailable 而非假精確。避免以任何 scalar 直接優化自然度。

### D-08｜P1/P2：測試覆蓋率與真實生命週期斷裂（CODE-ONLY；由其他代理提供驗證）
- test_player_loading.py 僅 L33 stub restore、L53 external open count；缺少 clear/remove/current/recreate、missing file restore/index shift、paused seek + lyric、shuffle/repeat 初始狀態、load/play/device failure rollback。test_engine.py:123–163、674–689 happy paths；實體 audio 测试可 skip。效能、架構代理的 real/fake engine 證據確認這些並非純假想。
- 狀態機 regression matrix：idle/loading/playing/paused/stopped/finished × click / restore / external / clear / remove / next／previous / seek / device-switch / error；注入不存在文件、decoder 第二塊失敗、device.start throw、rate rebuild failure、EOF producer close、async obsolete results。斷言 engine.path 與 current track 一致或皆空、lyrics current、position finite/有界、沒有幽靈播放、UI/Error 狀態更新一次、重新播放生成新 producer、設定與 restore 的游標對應真實 item。測試 fake engine 確定性 route 驗證；另 actual PCM mock callback，不靠真實硬體。
- 其他跨驗收：path case/NFC/NFD 掃描與同路徑幾何；cache mtime nanos、invalid nested records、異常路徑／空資料、原子寫中斷；GUI production Main.qml 的 Space shortcut vs focus；mini restore/restart bounding rect、不同 DPI/DPR、多螢幕 x/y 負座標、Tab/Shift+Tab 和 click-only；不要用單一 IconButton 強制 focus smoke（tools/check_qml_interactions.py:20–41、62–74）充當 true Tab/accessibility/視覺驗收。UI 代理實際 QTest 回報 Space 與 Return 行為不同。建 production offscreen harness fake engine，再做真實 Windows/macOS screenshot／GPU render／accessibility（MANUAL-VERIFICATION-REQUIRED）。
- 效能：test_dsp_graph.py:372–393 sys.getallocatedblocks() 使用兩個 mock Gain，不量 real-chain 瞬時 allocate/free 數；只保證未累積，不保證無 GC/jitter。測試 real DSP scratch buffer allocation/count、callback lock 壓力與快慢 read；效能同事注入持鎖 85 ms 可阻塞 writer。把解碼→回呼→QML UI 調度與 device callback budget 分開，不依賴一次 offline benchmark 的 max。tools/bench_callback.py:8–39 自述缺解碼與 QML render；實體 long-run deadline、dropout、endpoint/hardware 不可被 offline PASS 代填。

### D-09｜P2：門檻防縮水及 CI 證據不應只看整體百分率（遠端 VERIFIED，具治理代理佐證）
- 治理代理取回 PR #58 最終 head 6995971 的 run 45347376210 原始 job logs，Windows 695 passed/2 skipped/3 deselected、47 source files；macOS 671 passed/1 skipped/3 deselected、42 files；兩端 aggregate core/audio total 2879 statements/140 misses/602 branches/99 partial、93%；雙端 frozen adapter 驗證 PASS；audit 31 份套件於當時無已知警報。此為 2026-11-24 遠端 snapshot，非本地 Linux gate，非今日硬體端點通過。Windows skip 實際 default endpoint 缺裝置及 macOS 測試；macOS skip Windows 專屬。主分支 6ed0c32 與 PR head 不同，報告應分 SHA。
- .github/workflows/ci.yml:103–139、220–252 fixture cache key 只 runner.os+腳本 hash，ffmpeg 版本不固定，驗存在/非空只能擋完全缺件，不是 codec/語料/內容 hash 校驗。補 fixture manifest（generator commit+Python/NumPy/FFmpeg/mutagen versions、sample rate、frame/length、encoded type、SHA256、已知正負例），cache 命中仍驗 canonical WAV frame/category/metadata 及各編碼文件的可讀性；cache per OS/version，不跨平台假設固定壓縮 bytes。固定公開可重跑 toolchain 版本或明確版本矩陣。
- ci.yml:153–156、273–276 coverage 80% 為 core＋audio aggregate，不是逐核心分支門檻；大模組高覆蓋可掩蓋安全邊界或 error path 無測。建 per-critical module branch threshold（以現況逐步 ratchet）、no-unexpected-skip allowlist、收集測試總數/platform marker/matrix manifest、每個高風險 defect 的 regression-first 負控制。增加 R3 真實 FFmpeg smoke（短合成、隔離 tempdir），必要時 nightly 效能/codec matrix，而不是每個文檔 PR 重跑昂貴 build。維持雙平台 required checks，audit 是否 required 由治理接續。

## R3 建議實驗順序與通過條件

1. 先解決 D-01、D-04、DSP tail/transition/nonfinite 及來源品質判定；R3 offline 工具留在研究旗標，不改預設。
2. Pre-register 具體因子（depth/decomposition、ambient、HRTF、makeup、reflection）、比較對和停止規則、音樂 excerpt 與盲化主持者。用 dry+全部 wet+預先定義可接受基準；同一來源同 grid、上下文、profile、增益。短組拆分；重複控制測內部一致性。每組 0.1 LU pairwise、-2 dBTP ceiling、固定 listener volume/ANC/EQ/spatial=0，測實際原始電平 limiter GR 對照（不當自然度指標）。
3. 小規模個人 pilot 先確認 A/B 相同控制可重複，再把候選分到乾人聲、solo、自然樂器、寬立體聲、強 bass 等至少多類素材；ABX 預先指定比較、固定 16 或更多試次，計 exact binomial CI、修正多重比較；不把同一被試重複視為獨立族群樣本。屬性評分另外收音色/厚度、清晰度、中央位置、距離/頭外化、寬度、舒適/整體偏好。
4. 狀態：合成音訊數值 gate 可本環境完成，Windows/macOS frozen artifact gate 走 CI；真實裝置出聲、callback deadline、實體 GUI 及多日盲聽是 MANUAL-VERIFICATION-REQUIRED。用戶原有 XM4 個人偏好不是廣泛人群證據；主觀改善至少跨素材、隔日重測且既有 50–60% anchors 不退。若只「更寬」但自然度下降，不算產品改善。

## 一手研究來源（不是測試狀態證明）

- ITU-R [BS.1770-5](https://www.itu.int/rec/R-REC-BS.1770-5-202311-I/en)（programme loudness/true peak）、[EBU Tech 3341](https://tech.ebu.ch/publications/tech3341/) 與 [EBU loudness test set](https://tech.ebu.ch/publications/ebu_loudness_test_set)：以已知合格參考訊號校準量測，FFT oracle 只能作獨立數值檢測，並非代替標準合規測試；引入官方素材先看授權條件。
- [FFmpeg 官方 filter docs](https://ffmpeg.org/ffmpeg-filters.html#loudnorm)：input/output 分別量測、dynamic mode oversampling；本專案取輸入量且捨棄處理輸出是避免改變聽測對照的合理做法。
- ITU-R [BS.1116-3](https://www.itu.int/rec/R-REC-BS.1116-3-201502-I/en) 小損傷的隱藏參考雙盲流程、[BS.1534-3](https://www.itu.int/rec/R-REC-BS.1534-3-201510-I/en) 多刺激隱藏參考與 anchor（標準建議單 trial 最多 12 訊號），與 [BS.2132-0](https://www.itu.int/rec/R-REC-BS.2132-0-201910-I) 無既定最佳參考的主觀多刺激評估（其適用例包含 upmix/downmix）。R3 探索可借鑑 BS.2132 的 replication、分配設計與屬性評估，不宣稱完全照任一標準。
