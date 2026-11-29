# 聲學與 DSP 專項技術審查（A）

- 審查基線：`6ed0c321395f3f0e90140f6946e8224b9ffbd17c`，2026-11-29；僅研究與報告，沒有修改產品。
- 涵蓋：`core/{spatial,hrtf,reflections,dynamics,eq,dsp_graph,dsp,acoustics,rates,abcompare}.py`、`audio/{engine,analyzer}.py`、`bridge/audiofx.py`、`tools/probe_naturalness.py`、測試與自然度計畫。
- 本機證據：Linux、鎖定 Python 3.11 / NumPy 2.4.6 / miniaudio 1.71 的純程式重現；SciPy 比較另使用環境 Python 的 NumPy 2.3.5 與 SciPy，僅作離線 reference。不是 Windows／macOS 真實音訊裝置驗收。
- 專項回歸：以下 11 組共 **318 passed in 7.81s**；這表示舊測試成立，**不表示下面新邊界缺陷不存在**。

```sh
.venv/bin/python -m pytest tests/test_dsp_graph.py tests/test_dsp_properties.py \
 tests/test_eq.py tests/test_hrtf.py tests/test_hrtf_data.py tests/test_reflections.py \
 tests/test_spatial.py tests/test_true_peak.py tests/test_acoustics.py \
 tests/test_spatial_estimator_calibration.py tests/test_naturalness_probe.py
```

## 專項結論與優先級

現有架構值得保留：純 NumPy core、M/S 對稱渲染、正規化 Wiener 解、可測試的固定種子 STFT、區塊發布、失敗原子回退、獨立 true-peak oracle、等 LUFS 聽測方法，已超過一般只靠立體聲寬度滑桿的做法。不能把目前「100% 不自然」直接歸給單一公式或限幅器，也不能在沒有聽感因果證據時靠重複堆 HRTF/BRIR/Rust 改善。

| ID | 優先 | 證據 | 問題、檔案與行號 | 影響與驗收 |
|---|---|---|---|---|
| DSP-01 | P1 | VERIFIED（實際解碼＋純程式） | `audio/engine.py:402–414`、`audio/analyzer.py:134–154`：IEEE 浮點 WAV 可攜帶 NaN/Inf，decoder 產出的非有限值在無效果時穿透整條路徑；有效果時先污染分析與 Spatial 歷史，Limiter 的局部 sanitization 太晚。 | 在 decoder 與 source analyzer/graph 間定義有限 PCM 契約、以預配置 mask 無害化或停止該曲並提示；正常 finite PCM hard-bypass 仍逐位元一致。驗證無效樣本、後續有效區塊、新曲目、各效果組合；禁止 NaN/Inf 到裝置或統計。 |
| DSP-02 | P1 | VERIFIED | `core/spatial.py:175–178,376–387,455–498`：reset 未補起始半窗，sqrt-Hann analysis/synthesis 只覆蓋第一個 hop 一次；所謂完美重建只能成立於 steady-state；既有測試明文接受冷啟動淡入，屬現有設計限制，不是這次新回歸。 | 起始／seek／重新啟用的 1024 frames @48k 成為 Hann 半窗淡入，首樣本甚至完全丟失。明確定義 startup policy（若刻意 fade，須另行命名；不能稱完美重建）；補前半窗並保留延遲契約或設計合法轉場。測試首／末脈衝、neutral DC/噪音、全曲逐樣本 alignment、隨機分塊。 |
| DSP-03 | P1 | VERIFIED（脈衝 support；播放 EOF 推論 CODE-ONLY） | `audio/engine.py:271–299`、`core/reflections.py:359–366`、`core/eq.py:269–304`：`latency_frames`（到達延遲）被當成完整 drain 所需的時間，跟離線 `tools/probe_naturalness.py`（L276–301） 明確區分 tail 的契約不一致。 | 最後近 28ms 的獨立立體聲反射與 FIR 後半可能遭截斷（實際長度依 callback padding）；定義 per-stage latency/tail/flush policy、精確 PCM 及 source cursor；測試 EOF 最後一框脈衝＋無限長補零 oracle、不同 callback size、實際下一曲與 gapless 策略。分析器只取真實來源 frames，而不是生成的 drain 零。 |
| DSP-04 | P1 | VERIFIED | `core/reflections.py:213–218,231–241,368–394,437–472,493–508`：stereo 與 binaural 各自 FIR input tail，只更新生效的一份，切模式回來重播舊歷史；`core/dsp_graph.py:119–124,262–263` Hard Bypass 跳過全部狀態推進且退出無 reset epoch。 | 使用者切 binaural→stereo 可播出已過去的聲音；Hard Bypass API（非目前 UI）也有過期狀態；amount=0 → graph detach/reattach 有 reset epoch，與此缺陷不同。回呼端以 graph generation 管理新模式的 history ownership；無縫時預熱狀態並對齊 wet/dry 延遲淡化，不能在主執行緒直接清 buffer。加入 profile/toggle/seek/bypass 的零輸入、舊脈衝回放、跨兩級發布競態回歸。 |
| DSP-05 | P1 | VERIFIED | `core/hrtf.py:548–562,584–617` 只檢查頻率、尺寸、有限數和 centre 非零；front/surround 耳全部零仍當成實測，`spatial.py:714–726` 100% wet 可沉默；反射也會稱 measured。 | 驗證每必要方向與耳的 impulse energy（相對有效 reference）、非退化耳間差及合理動態範圍、有效 support、不同取樣率重取樣後仍非零，保證整組選擇同一 profile / hash 或整體 fallback；拒絕資料需有原因、可聽裝置測試仍另做。 |
| DSP-06 | P1 | VERIFIED | `audio/analyzer.py:134–150`、`core/dsp.py:53–61,208–235,269–320`：為了分析截止頻率把 PCM 混 mono，反相高頻會互消；`core/quality.py:96–106` 量測值與推定品質共用 confidence。 | 立體聲本來有高頻卻被疑似假無損；把來源分析改為各聲道頻譜能量/功率合併，visualizer 仍可 mono；分開顯示「解碼/重取樣後量到的 cutoff」與「推定轉檔／bitrate」。真實格式本身不證明音質/母帶。 |
| DSP-07 | P2 | VERIFIED | `core/hrtf.py:446–458`：Fourier resample 直接 rfft→irfft(n=M)，忽略新舊 Nyquist unpaired bin 拆分/合併；`core/acoustics.py:198–203` 的 TP oracle 已有正確的 upsample half-bin 範例。 | 對長 HRIR 的單一最高頻格影響通常小，但 parity 與重取樣是數值契約；注意 HRIR 欲保留 FIR DC/積分增益，原法省略 M/N **可能正是正確約定**，不能誤當全頻 amplitude bug。修 Nyquist bin 並用獨立 oracle，驗同一物理頻率複數響應、ITD 秒數和 DC sum。 |
| DSP-08 | P2 | VERIFIED | `core/eq.py:107–145` 在低取樣率仍讓不存在的 16k 等 band 參與 preamp/高頻錨點；`core/reflections.py:122–140,270–272` 8 kHz output 下直接設 7 kHz LP cutoff (> Nyquist)，產生不合理的反射響度。端點確有切 HFP／24k 路徑（`bridge/quality.py:165–198`）。 | 選支持取樣率下限或 clamp band/HP/LP 至有效頻域；有效 band 專用 headroom（設定保留但 unavailable slider 明示、不影響訊號）；測 8/16/24/32/44.1/48/96/192k。暫不宣稱這些是使用者實耳已發生的問題。 |
| DSP-09 | P2 | CODE-ONLY + peer offload measurements | `core/eq.py:296–301` 每 channel 配多份 FFT/ifft/astype，`spatial.py:538–548,695–745` 與 `reflections.py:403–433` 有可避免 numpy 中間配置；`core/dynamics.py:233–257` 仍有 rolling min O(n·lookahead)。 | 優先依實體 callback p99/max、deadline miss、dropout、切換狀態測量；EQ 預配置 workspace + FFT out、反射環形兩段 copy、Spatial ufunc out 優先，partitioned FIR 或 Rust 待資料證明。不可先重寫整條或把 shared VM 結果等同 device。 |
| DSP-10 | P2/研究 gate | CODE-ONLY + 現有工具／測試證據 | `tools/probe_naturalness.py`（L94–147,760–905,913–920） R3 arm 可跑但仍需受控因果試驗。ambient-only 用 stereo，HRTF-only 用 binaural，decomposition-only 與 HRTF-only 的比較有 renderer 差異；blind diagnostics/answer map 應與 listener package 物理分離。 | 在現有自然度計畫上增加同 renderer 的 controlled contrasts/完整 factorial，dry reference/hidden repeat、兩曲以上多種內容、per-listener 多次／隔日、同硬體固定；原始音量診斷與 limiter-inactive 聽測分列，不把主觀自然度當 IACC 或 LUFS 的函數。 |

## 10 輪實際技術審查與討論紀錄

### 第 1 輪：STFT/PCA 主線與重建邊界

`spatial.py:500–549` 對 2×2 covariance 的 Hermitian closed form (C−λ₂I)/λ₁ 正確表達單 rank-1 direct + isotropic ambient 模型中的 Wiener/MMSE 投影。它不是源分離 oracle：同一 time-frequency cell 多個相干樂器、非等功率環境、快速 onset 與 AB 收音皆可能違反模型。EMA 0.85 @48k/1024 hop 的時間常數約 131 ms，典型 90% 步階到位約 302 ms；不是「90% <100ms」現已達成的證據。可先測多階段 tone/noise、方向與 level change，考慮 attack/release 或 coherence-dependent 平滑而不直接改預設。

中段 PR 正確不等退出／進入邊界。以 neutral STFT 輸入常數 0.25，宣稱 latency 2048 對齊後數據如下（NumPy 2.4.6）：

| 對齊 frame | 0 | 128 | 256 | 512 | 768 | 1023 | 1024 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 實際 output | 0 | 0.009515 | 0.036612 | 0.125 | 0.213388 | 0.2499994 | 0.25 |

這正是單窗 Hann 權重；理想 neutral output 應完整重建 0.25（除非明文聲明另外淡入）。`test_spatial.py:149–171` 明文將第一個 hop 作淡入 warmup 排除，故這不是新發生的 regression，而是既有選擇；建議在現有 naturalness/transition gate 內重審該選擇，並明示 cold-start fade contract。可參照 SciPy 官方 STFT 說明，重建需 Nonzero Overlap Add 及完整視窗 coverage，邊界補零是工具選項之一。與測試代理交換證據：對方確認目前兩種分塊比對同 renderer，沒有頭尾獨立 oracle。

### 第 2 輪：物理尾巴不是群延遲

architecture 代理交叉提出播放 cursor、source analyzer 污染問題；我確認 `EarlyReflections` impulse support，根據實際運算而非只看文件：

- Stereo reflection 48k：0.2 同相雙耳 impulse，latency=0，有效 output >1e−8 到 frame 1360（28.333 ms）；總雙耳平方能量 0.08157552，其中 frame 0 以後 0.00157552。
- EQ 48k：第一 band +12 dB、0.2 impulse，latency=511，非零直到 frame 1022；latency 之後能量 0.000034929，總 0.00304625。
- 這不等於每首曲實際少固定 28ms：engine 會向上補整區塊，偶然補足部分尾巴，但沒有 complete-tail 保證；offline probe 本來就用 latency+tail，與產品不一致。產品要定義「完整效果尾、保持原曲時間或無縫專輯」三者取捨；拖曳、skip 與自然 EOF 應區分。與 architecture 代理一致：不要把 fake silence 算進來源統計。

### 第 3 輪：熱切換／旁通狀態所有權

performance 代理指出 graph publication 已攜帶 spatial/reflections snapshots，但 latency 讀 live property；我重現兩個回放舊音的狀態錯誤：

1. Neutral Spatial，48k/1024 block，存入 .5 impulse at n512，Hard Bypass 十個全零區塊，再啟用。新輸入全零卻出現 0.25 peak 舊聲。此 API 目前主要由測試使用，仍違反可預期的重入契約。
2. 真實 UI 路徑 `AudioFxController.setBinauralEnabled`：standalone EarlyReflections，48k/256 block，1536 frames 中 n1000 的雙耳 .5 impulse；切換 binaural，20 塊全零（106.7ms），切回 stereo，下一個全零 block 冒出 0.030708333。原因是兩套互斥濾波 input history 沒有更新／reset。測試代理也對兩方向重入 oracle 表示支持。

建議實作 callback-owned generation，先把歷史生命週期與 transport transition 狀態做正確，才上 dual-pipeline fade。Hard Bypass 的 bit-identical 契約和無縫 A/B 的固定 delay 契約必須拆開。Delay 對齊不是任意乘兩個 gain；切換要避免 samples 時間跳躍、重複與缺失。代價與增加的 CPU 由 performance/device gate 衡量。

### 第 4 輪：HRTF 資料與聲學可信度

M/S sum/diff 化簡只在左右對稱虛擬場景成立；`hrtf.py:131–155` 的 pair-share、layout common EQ、中心 compensation 是成本合理的方案，不應拿它冒充真正任意三維物件。合成球形模型缺耳廓；個人 HRTF 也不是偏好必然較好。York SADIE II 原作者 2018 研究實際有某些通用 profile 較廣受偏好；保留 opt-in 聽測合理。

load_filters 拒絕 malformed npz 和 overlong resampling，卻允許只具 centre 能量的 profile。已重現 `ipsi=contra=zeros((3,128)); ipsi[0,10]=contra[0,10]=1; azimuths=[0,30,110]` 回傳非 None，五條耳響應峰 [1.0000000000000269, 0, 0, 0, 0]；這不是有效 measured HRTF。R3 explicit_profile 名稱與 hash 不會抓到內容本身零響應。另需檢查 `reflections.py:303–347` 的非因果對齊、裁切後 kernel 支撐和能量正規化：對 512 taps 被允許但裁成 385 taps 的最差 HRTF 不可只看原始長度，應量 truncated energy、負時間 wrap 與每耳 delay，再決定是否拒絕或改分區卷積；真實 dataset 尚未跑這項確認。

額外 root 挑戰 `tools/import_hrtf.py`（L84–107） 的 WAV 格式辨識，本機鎖定 Python 3.11 已實際驗證（DSP-05b，P1 VERIFIED）：PCM 32-bit 整數 `[[-2147483648,1073741824],[2147483647,-1073741824],[536870912,-536870912]]` 正確應為約 `[[-1,.5],[1,-.5],[.25,-.25]]`；實作卻將 raw 32-bit 整數 bit-pattern reinterpret 成 float，分別得到 `[[-0,2],[NaN,-2],[1.084e-19,-3.689e19]]`。反之真正 IEEE float tag 3 的 WAV 交給 Python 3.11 `wave.open` 得到 `Error unknown format: 3`，所以此分支既無法讀到所宣稱的 float WAV，又錯讀合法的 PCM32。須按實際 WAV format tag 識別、正規化整數 PCM、明確拒絕不支援格式或用驗證過的 parser 解碼 float；測 16/24/32 PCM signed、IEEE float tag 3、malformed、nonfinite、實際 importer roundtrip，無法只檢查樣本寬度。亦需在 `pick:131–140` 與 near-ear detection `:156–178` 保留每個 source signed azimuth（不混選左右半球後套一個全域近耳設定）；CODE-ONLY，需混號 dataset oracle。

### 第 5 輪：重取樣與低取樣率行為

SciPy 的 official Fourier resample docs 明說 parity 改變必須處理 unpaired Nyquist bin；比較其 waveform resample 乘以 N/M 作 FIR 面積保存 reference，unit impulse N=512→M=557 最大 absolute error 0.0017953321（N8→M16 是 0.0625，N16→M8 是 0.125）。DC sum 仍相同。故問題是高頻邊界而非全頻音量；不用引入 SciPy runtime，只做公式迴歸。

更直接的輸出端問題：16k sample rate，EQ 16k band 拉 +12 dB（不在可用帶寬），量 100/1k/2k 頻響約 −12 dB。8k 的 reflection 300–7000 Hz bandpass（43 taps）在 2k、3.5k 增益 2.002、2.001，約 +6dB。產品若要跟藍牙 HFP 等端點走低 rate，就必須明確不可用 band 與濾波規格；若不支援低 rate，應在 format negotiation 確認而非以無效 cutoff 運算。此發現已傳 root。

### 第 6 輪：非有限 PCM 經實際 decoder 穿透（安全契約）

以有效 RIFF/WAVE fmt=3、float32 stereo @48k 建立 1024-frame WAV，刻意在 frame100/101 左聲道放入 NaN/Inf；其餘為 .1/.2。miniaudio 原樣解碼 2 個 nonfinite。AudioEngine graph 空且 volume=1，`_process()` output 同樣 2 個非有限值；`Analyzer.tick()` 發出 FFT runtime warning，回傳 spectrum rms=nan，LevelStats rms_db=nan/peak_db=-200。Limiter 的 nonfinite unit test 本身能通過，卻沒有保護 source analyzer 或在 Hard Bypass/graph empty 生效，也無法復原先前 Spatial 的 EMA 被污染。測量結果傳 root / testing / performance，後兩者建議端到端 WAV 測試與預配置 mask，且不能提高 callback allocation/deadline 成本到不可用。

### 第 7 輪：來源品質與反相消失

architecture 代理要求挑戰 mono rolloff 及 confidence。實驗 L=.2 sin1k+.2 sin20k，R=.2 sin1k−.2 sin20k，48k 反覆 8 秒、小 block feed，46 個 FFT windows，得到 cutoff=1083.984375 Hz、96 kbps 以下或傳輸限制、suspected_transcode=True；將 R 改同相等於 L，cutoff=20080.078125 Hz，256–320 kbps、suspected_transcode=False。兩者每一耳實際都具有同樣 20k 能量，結果不能代表檔案品質。以每耳功率頻譜聚合，測反相/單邊高頻、mono、multi-rate resampling 及已知低通。若將來需要「來源」獨立於輸出取樣率，另做背景只讀 decode source metadata rate 探針；不能把當前播放 pre-gain 誤稱原始未重取樣 PCM。

### 第 8 輪：限幅器、EQ 與 callback 效能

新版 Limiter 有獨立 4×/8× FFT true-peak oracle、長 FIR 分數相位偵測、左右連動 gain、跨 block history；既有 192k 和 extreme/nonfinite 單 stage tests 是優點。其 -1 dBTP 為有限插值的工程目標，不是 DAC 或藍牙 codec 後的保證；user volume 在其後，若任意 time-varying gain 改波形仍須驗整條實際 output。不要為了避免 limiter 常動直接拿掉安全層。Release dB/s 隨 rate 換算、lookahead 與 TP taps 固定為 sample-domain；高 rate 下 attack 時間縮短是應明確驗證的設計取捨，不是已證明失真。

performance 代理交叉提供鎖定環境 48k/2880 full binaural offline p50 1.243ms、192k/256 p50 1.592ms >1.333ms 期望 callback 週期、192k/11520 p50 ~4.460ms，均不是權威 device 量測。這證據支持先改善 FFT capacity/實際 block 成本、分區 FIR 候選及記憶體配置，再考慮 Rust。保留 Python 參考路徑，用 fixture 驗 float precision、參數瞬變、資料授權、ABI/打包、不同平台 deadline；不直接因 Rust 語言特性宣稱音色改善。

### 第 9 輪：R3 聽測因果與 provenance

`tools/probe_naturalness.py`（L717–905） 的 source/core hashes、global-hop aligned preroll、真實 postroll、共同 preattenuation 到 limiter 全程未介入、一次固定 gain 匹配到 0.1 LU、量化 WAV 回量、3.11＋依賴版本與 seed 是正確的可重現方向。Limiter-inactive export 不是原本 mastering level 的播放器體驗，故 normal level gain envelope 必須並列。對低振幅的 PCA robustness 已有改善；HRTF weight / `_compensate` 的絕對 EPS 仍使極低振幅非比例：我以 RMS ~0.01 noise 換算尺度，-24/-48/-72dB normalized difference 約 5.3e−8/5.4e−8/1.9e−7，-96dB 約 .00263，-120dB 約 1.14；一般音樂聲壓範圍不是已證明影響，極低段落需另列而非先改 EPS。

和 testing 代理交換：對方先以實際生成 16 WAV 重跑 R3 得 pairwise spread 0.05 LU（其專項有完整方法），也指出 diagnostics.json 本身列 blind-id 與 arm 對照，僅不同檔名不代表 listener 不可見。設計上 R3 ambient-only、decomposition-only 目前是 stereo renderer；要知道對最終 binaural chain 的貢獻，應至少再建立同固定 HRTF/no HRTF 各自內部條件：
- 分解 estimator on/off × depth on/off（固定 width、ambient、makeup）。decomposition-only 是用估計器控制 depth，不是獨立 stem 精準度；
- 固定 renderer 下 ambient contribution on/off，必要時 dry-front vs true HRTF front，reflection pair 保持一致；
- 固定 signal path 的 adaptive makeup on/off，另列原始 gain envelope，並比較 50/60/75/100；
- source clips: 乾 mono vocal、弦樂/自然錄音、寬 synth stereo、密集 bass、強瞬態/低量段，各含 overlap/cold-start 和 repeated hidden reference。避免一人一首外推。

ITU BS.1116-3 用隱藏參考的雙盲方法評測細微 impairment，是「差異/劣化」實驗，不能直接代替 preference/naturalness；BS.1770-5 是響度和 true-peak measurement 依據，非聽感結論。IACC_E3 要定義已知 direct index、early/late window 與 octave filter，不把低 IACC 當完美自然度或故意壓低 correlation 讓數字好看。

### 第 10 輪：交叉收斂、可落地的順序

已交換具體發現與 architecture、testing、performance，接受其對 EOS/分析器獨立 oracle、不正確對齊、測試自身不能證明產品、裝置效能證據等挑戰。這 10 輪是實際完成的分項回看／peer exchange，不宣稱 10 次均為 live 多方會議。

1. **先 P1 correctness**：decoder finite boundary、source-quality anti-phase、EOF tail/latency policy、STFT startup、reflection/graph mode history 與 measured-HRTF energy validity；每一個小 PR 有新增失敗→通過的獨立 deterministic fixture。任何轉場不得靠重映射 100% 或改含義逃過測試。
2. **再 P2 verified numerics**：HRIR Fourier parity + low-rate filter domain，音量斜坡後 true peak、不同 sample-rate 攻擊時間、profile impulse truncation energy。
3. **再 R3 controlled listening**：同路徑 factorial、密封 answer package、等 LUFS、無限幅對照與原始聲壓版本、跨曲風及 repeat，從證據決定 C/D，而不是立刻進 F/G/I。
4. **效能與產品驗收**：Windows/macOS device mode 各 ≥5 次、取得 p50/p95/p99/max/deadline misses/underruns、QML+裝置+實際 GUI／cold-start；目前全是 Linux 純程式／離線，不認可 product release。
5. **條件候選**：如果仍呈現多 direct 聲源遮蔽，試局部 rank-aware/direct confidence 或學習型 separation 離線對照，不必先接 ML runtime；如果確定是 HRTF timbre，試同 layout 的 center broad EQ、phase/cue strength；若是真實外部化不足，才考察 dense HRTF、BRIR partitioned convolution、head tracking（設備支持）與 headphone compensation（裝置狀態已知）。保持使用者可回退到現版。

## 純程式最小重現摘錄（非產品修改）

在基線根目錄執行 `PYTHONPATH=src .venv/bin/python -` 並輸入：

```python
import numpy as np
from aurora.core.spatial import SpatialUpmix
from aurora.core.reflections import EarlyReflections
from aurora.core.dsp_graph import DspGraph
from aurora.core.hrtf import load_filters
from pathlib import Path
import tempfile

s = SpatialUpmix()
s.amount = 1; s.depth_db = 0; s.surround_level = 0; s.width = 1
s.prepare(48000, 2, 1024)
x = np.full((8192, 2), .25, np.float32)
for i in range(0, len(x), 1024): s.process(x[i:i+1024].ravel())
print(x[2048+np.array([0,128,256,512,1024]),0])

r = EarlyReflections(); r.amount = 1; r.prepare(48000, 2, 256)
x = np.zeros((1536,2), np.float32); x[1000] = .5
for i in range(0, len(x), 256): r.process(x[i:i+256].ravel())
r.binaural = True
for _ in range(20): r.process(np.zeros(512, np.float32))
r.binaural = False
y = np.zeros(512, np.float32); r.process(y)
print(np.max(np.abs(y))) # 0.030708333

with tempfile.TemporaryDirectory() as d:
    path = Path(d)/"zero-directions.npz"
    a = np.zeros((3,128)); a[0,10] = 1
    np.savez(path, sample_rate=np.int32(48000), azimuths=[0,30,110],
             ipsi=a, contra=a)
    f = load_filters(48000,2048,path)
    print(f is not None) # True（應拒絕退化資料）
```

上述多數是其獨立 stage 層的驅動，僅 DSP-01 實際經 miniaudio WAV decoder 與 AudioEngine，不能代稱整機裝置／實際聲學聽測。IEEE float WAV 重現可用 struct 構造標準 RIFF：fmt chunk 16 bytes, format tag=3, nchannels=2, rate=48000, byte_rate=384000, block_align=8, bits=32；data float32 如第 6 輪所列。Source analyzer 重現可直接 `Analyzer(48000).push_interleaved(x[i:i+2048].ravel()); .tick(1/60)`，重複 8 秒，再 `.rolloff(lossless_container=True,source_sample_rate=48000)`。

## 外部一手參考（本次重新查證，2026-11-29）

- SciPy 官方 [STFT](https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.stft.html)、[iSTFT](https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.istft.html)：重建 NOLA 與 boundary coverage，對應 DSP-02；不代表需要引入 SciPy。
- SciPy 官方 [Fourier resample](https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.resample.html)：Nyquist unpaired bin 正確處理，對應 DSP-07。
- Goodwin、Jot，[Spatial Audio Scene Coding (AES 125, 2008)](https://aes.org/publications/elibrary/elibrary-page/?id=14659)：場景表示分離 rendering 與 primary/ambient decomposition，支持保留架構而不宣稱可還原個別源；本 repo PCA/Wiener 公式另由程式與數學檢查。
- [ITU-R BS.1770-5](https://www.itu.int/rec/R-REC-BS.1770-5-202311-I)：響度及 true-peak 測量。
- [ITU-R BS.1116-3](https://www.itu.int/rec/R-REC-BS.1116-3-201502-I)：細微 impairment 的隱藏參考雙盲主觀方法；本專案 preference/naturalness 是另定量表，尚不宣稱正式合規。
- University of York [SADIE II Database](https://www.york.ac.uk/sadie-project/database.html)；Armstrong 等原作者 [A Perceptual Evaluation of Individual and Non-Individual HRTFs (2018)](https://eprints.whiterose.ac.uk/id/eprint/137829/)：HRTF 的 timbre、空間感與偏好是不同感知項，個人化不是保證較受偏好。資料集許可應與 reader license 分別審查，不擅自下載/散布原曲或商業資料。
