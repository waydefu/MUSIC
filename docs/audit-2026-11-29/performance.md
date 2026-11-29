# B 組 — 即時音訊執行、效能、並行與 Rust 遷移專業審查

基線：`6ed0c321395f3f0e90140f6946e8224b9ffbd17c`；日期 2026-11-29。只審查與報告，不修改原始碼。已讀根 `AGENTS.md`、`docs/CURRENT_STATUS.md`，遵循原始音訊必走 `stream_file`、Qt 模型主執行緒、DSP transactional fallback、硬 bypass bit-identical 與實機效能驗收等既有約束。

## 結論

**P1：先修播放生命週期、解碼錯誤通報、分析器阻塞和回呼容量契約，再量測剩餘熱點。** 現在沒有足夠證據批准全量 Rust 改寫；也不能從 CI 或離線平均時間宣稱音訊沒有掉音。NumPy 已原生執行大量算術；Python 化的解碼/回呼進入 GIL、實時執行緒等 UI 鎖及錯誤狀態才是不同層級的問題，Rust DSP 不會自動消除它們。R3 仍為自然度研究主線；效能工程不可偷改音效語意或預設強度。

證據分級：VERIFIED 指下述特定最小重現於鎖定的 Python 3.11.18 / NumPy 2.4.6 / miniaudio 1.71 直接執行得到的結果，不等同完整 gate 或實體硬體認證；CODE-ONLY 指程式碼推理；MANUAL-VERIFICATION-REQUIRED 指產品真實音訊硬體與 UI 負載。本次沒有開啟實際音訊裝置。

## 10 輪實質審查與交叉討論

| 輪 | 主題、挑戰與回覆 |
|---|---|
| 1 | 審引擎 stop/load/seek/play 與 UI 傳輸；向 Architecture 提出 stop 留 path 的疑問，對方交叉確認切換音樂庫、刪除正在播放項目與索引/metadata 不一致。 |
| 2 | Architecture 追問 EOF 重播；以鎖定 miniaudio 1.71 原始碼與 160-frame WAV + fake device 驗證 GEN_CLOSED 重播假成功；回覆目前 master 與 pinned 版的 running 處理差異。 |
| 3 | 注入 rebuild/start/decoder 失敗、seek NaN；傳送 Testing 與 Architecture 作失敗狀態 gate，Testing 確認既有 happy path 不覆蓋。 |
| 4 | 分析器 RingBuffer 鎖：交叉 Testing 現有並行測試只證明 snapshot 正確性；以 85ms reader lock 故障注入，證實 writer 阻塞。 |
| 5 | 交叉 DSP 的 latency publication 與 hard bypass：DSP 重現停用 10 塊仍回放舊脈衝；確認硬 bypass 與即時轉場不得混為一談。 |
| 6 | 查剩餘 ndarray 配置、FFT 工作區與固定尺寸的計算量；DSP 複審 EQ/spatial/reflections 熱點，互傳高取樣率短塊量測結果。 |
| 7 | 研究 miniaudio 鎖定版 decoder buffer 與 384kHz 容量落差；Testing 收到實際最小重現及邊界 gate。 |
| 8 | Governance 問同取樣率端點切換；比對 engine 預設裝置與 Quality 輪詢，回覆需雙同率端點實機驗證後才可確定 backend 路由行為。 |
| 9 | UI 問 mini/paused 時 tick 成本；交叉確認每幀無條件 FFT、metadata drain；UI 回覆 MotionController.note_frame 未接 render clock，不能將 60Hz tick 當 GPU FPS。 |
| 10 | Bench 完整度、GC 指標、Rust 邊界；與 DSP 交換曲尾 flush 與 source analyzer 零填入污染、非有限樣本的驗收線，結論採全鏈 budget gate → 單一 native kernel → 必要時原生回呼，而非全量改寫。 |

## B-01　P1 — 已停止、已結束與可重播狀態混淆（VERIFIED + CODE-ONLY）

- `src/aurora/audio/engine.py`（L213–220,303–317,340–368,483–486）：stop 丟棄 device/callback 與 frames，但留著 `_path`、duration、finished；EOF 也沒有標記 callback 已耗盡。重播時只檢查 callback 不是 None，沒有檢查已結束狀態。
- `src/aurora/bridge/player.py`（L289–315,477–506,647–669,710–711）：toggle 只有 engine.path 為空才選曲；clearPlaylist/loadLibraryPlaylist 和 removeAt(current) 僅 stop，前者可使新歌單按播放無效果，後者可能展示新索引但保留舊的 engine/歌詞/封面/音質資料。repeat=off 播完後 pause 因 `_playing=False` 早退。
- 鎖定版 pyminiaudio 1.71 的 `PlaybackDevice._data_callback` 捕獲 StopIteration 後清除其 callback_generator 但沒有設定自身 running=False。Aurora 仍持有耗盡的 generator。下次 `start` 可能空播，`AudioEngine.play` 還是把 `_playing=True`（真實裝置起始時序待驗）。
- 最小重現（160-frame 48kHz stereo int16 WAV，沒有實際裝置）：`load=True; pump=160,0; finished=True; callback=GEN_CLOSED; fake device start(cb.send(1024) catch StopIteration); play=True; is_playing=True; finished=False; pump=0`。另一個新 engine：`load; stop; path=原 WAV; callback=None; seek(0)=True; pump=160`。說明舊媒體可被意外復活。
- 修法：明確 transport 狀態 EMPTY/LOADED/PLAYING/PAUSED/ENDED/FAILED（可簡化名稱，語意不可模糊），unload 清空 path/duration/finished/position；保留 pause 的 generator，不同於 stop/unload；ENDED 重播需重新 prime 本曲，再啟動裝置。每次切換 generation，勿讓舊 end/degrade 回呼驅動新歌。UI 單一提交 media state，對刪除/清空/載入失敗同時更新 index、封面、歌詞、quality，發送必要 notify。EOF 在 UI 執行 device stop/close，不從音訊 callback stop。
- Gate：假裝置注入同步 on_end、start 失敗；clear→新歌單→Play，delete-current→Play，EOF repeat off→Play；seek 舊曲不可復活、舊 finished 不可跨 track generation 觸發 next；Windows/macOS 真實裝置確認尾端停止與重播。

## B-02　P1 — 回呼錯誤與輸出格式重建假成功（VERIFIED + CODE-ONLY）

- `engine.py:171–196,224–269,303–317,346–368,390–414`：configure_output 忽略 rebuild/play 的回傳，seek rebuild 成功但 play 失敗仍返回 True；`player.py:310–315,575–591,685–688` 又不處理 load/play 失敗甚至可能 toast 已成功對齊。
- 鎖定環境重現：載入短 WAV 後刪除來源，再 configure_output(44100) → True，`callback=None; path=舊檔; seek=False`。本情境為合法檔案變更測試，不需模擬端點。seek(float('nan')) → ValueError。`engine.py:351,359` 沒有 finite guard。
- `engine.py:257–263,288–293,390–414`：只有 DSP graph 保證例外 fallback；上游解碼器/Analyzer/volume 並非同一安全網。鎖定 pyminiaudio `stream_with_callbacks` 只捕獲 StopIteration 呼叫 end_callback，而 `PlaybackDevice._data_callback` 的一般 Exception 清空 callback 並向外拋。注入第二塊 DecodeError 得到 `DecodeError; is_playing=True; finished=False; callback=GEN_CLOSED`，不是自然 EOF，UI 不能察覺。這證明供給層失敗處理缺口，不等價於所有現有編碼都會觸發錯誤。
- Device.start 在 pyminiaudio 1.71 先設 callback_generator，再呼叫 ma_device_start；若 native start 失敗就 raise，未還原 generator。Aurora 保留 _device，未 close/reset；下一次 start 很可能被「already started」擋住。這項需 fake device 按相同行為重現。
- 修法：增設 `take_transport_error()` 或等價不可變 generation-tagged event，分辨 EOF/解碼/裝置錯誤，保留故障診斷而不盲目重試；callback 只發布事件與有界靜音，主執行緒負責裝置停止/重建；所有 load/rebuild/play 結果正確往上傳，失敗清理/回退到明確狀態。sample_rate/seek 等入口檢查合理域與 finite，輸出格式在成功協商前不可假稱已對齊。失敗時可有明確重試 UI，不能一直遺留假播放狀態。
- Gate：file delete/permission/invalid format、模擬 decode fail 第 N 塊與裝置 start/stop fail；驗證穩定停止、錯誤只通知一次、再次載入有效檔正常播放，並確認不丟失真實出聲的尾端。

## B-03　P1 — 分析器使用阻塞鎖進入音訊 callback（VERIFIED，實機掉音待驗）

- `src/aurora/audio/analyzer.py`（L38,46–65,67–102,134–137,141–154）：音訊 writer 兩次 lock，UI reader 也持鎖作 NumPy copy/concatenate；不是 bounded wait。若 UI reader 已持鎖後在 OS 被調度下線，優先級反轉足以影響回呼。
- 故障注入：同一 RingBuffer，reader thread 在 `with r._lock` 內等待 event，writer thread 呼叫 write(np.ones(2880,float32))，85ms 後 writer 仍 alive，release 後量到 85.39 ms；超過 48k/2880 的名目 60ms period。這證明 unbounded dependency，不代表實機已量到等長 glitch。
- `tests/test_engine.py`（L496–534） 的同步測試保障一致 snapshot，不能保障 deadline。不可直接移除鎖任由 UI 讀到不一致資料；NumPy 操作可能釋放 GIL。
- 優先候選 A：保留 lock 保護但 writer 使用非阻塞 try-acquire；若競爭就丟 **分析資料而非音訊**，記錄 drop_frames/discontinuity，分析器遇到 gap 必須重置 pending STFT 連續性及標示統計涵蓋率。兩 ring 單元要共享 block sequence 或明確 gap，避免複製一邊成功一邊失敗讓量測假同步。候選 B：有界 SPSC ring（miniaudio 提供 ma_pcm_rb API），producer/consumer 各自 cursor 與記憶體 ownership；不可在純 Python 自稱 lock-free realtime 保證。
- Gate：故障注入 UI 持鎖、1000 隨機分塊、reader 落後、wraparound、dropped gap 數據精確、callback 不等 reader 且原音完整；持續實機 QML+音樂庫壓力下量測 frame/deadline misses。自然度/音質降級標籤不得被漏報。

## B-04　P1/P2 — 解碼器容量契約與音訊 callback 上游 I/O（VERIFIED + MANUAL）

- `engine.py:38–40,106–114,244–252,257–264,288–293`、`core/constants.py:17–25`：graph 以 2×名目回呼準備，解碼卻固定傳 frames_to_read=1024。實際 miniaudio 1.71 `_samples_stream_generator` 配置 max(frames_to_read,16384)；超過則拋 MiniaudioError，不會進入 graph fallback。
- 最小重現：合成 1 秒 48kHz WAV，AudioEngine(384000) 負責轉換，graph max=46080、名目 60ms=23040；`load=True; pump(23040)` → `MiniaudioError wanted to read more frames than storage was allocated for (23040 vs 16384)`。384kHz 實際 backend 是否送 23040 尚未驗證；即使沒有，patch 仍應釐清最大請求與 API 保證。
- 相同鎖定版上游 CFFI generator 每個 block 呼叫 ma_decoder_read_pcm_frames、準備 FFI frames_read 及 array.frombytes，這部分直接在 device callback 的 generator chain 執行。慢儲存、隨機 seek、解碼 CPU 與 OS I/O 不包含於 `TimedEngine._process` 指標，且可能沒有 bounded wait。
- 修法兩階段：先統一 engine/decoder/graph 最大請求契約，經有界 chunk forwarding 或在初始化配置足夠的 decoder buffer（保留 stream_file 中文路徑 invariant）；超容量安全回報且不死掉。後續若實機證明 decode/I/O 主導長尾，解碼與重取樣移到工作執行緒，經有界預填 PCM FIFO 供 callback；以 high-water/low-water、underflow counter、seek/track/rate generation flush、backpressure 定義處理，不以增大無限佇列代替好架構。只在需要時引入 native SPSC。
- Gate：8/24/44.1/48/96/192/384 kHz、block 1/256/1024/nominal/headroom/oversize、單/double channel（產品仍輸出 stereo）；跨平台確認中文路徑、seek、錯誤事件、FIFO underflow/overflow、drop/underrun 不污染曲目位置。

## B-05　P1/P2 — 轉場 publication 與延遲/曲尾語意（交叉 DSP）

- `dsp_graph.py:143–148,181–210,262–298`；`audiofx.py:246–254,289–303`；`eq.py:216–244,269–287`：新 snapshot 控制與 stage list publication 分離於 latency 查詢。Spatial/early reflection 作同區塊 snapshot 是良好修復；但主執行緒依 live property 計算 latency、EQ 的 publication 仍獨立於整鏈 graph snapshot，在 UI 更新與 callback 間可跨版本。硬 bypass 直接 early return，復啟如果 stage 未移出且 epoch 未改，可返回滯留的舊訊號。DSP agent 已以脈衝注入驗證：0.5 impulse at frame512 + 10 零塊 bypass，復啟仍見 0.25 峰值。
- `engine.py:125–136,294–299`：position 讀即時 latency，切換時時間軸可跳躍；flush 用 latency 並不涵蓋反射等尾音（尾音與群延遲不是同一物理量），補零還經過 source analyzer。R3 離線程序已配置較長尾，需以同一規格對齊產品；不將為 benchmark deadline 好看而強制 padding 的行為當作音質需求。
- 修法：publication 攜帶 block 一致 latency + processor parameters，輸出 callback 記錄「已提交」generation/latency，UI 依 committed cursor 報告。明確 flush tail frames 與 latency 分開；source analyzer 只吃原始 decode frames，synthetic silence 不污染統計。hard bypass 必須 bit-identical，若復啟歷史不再有效則 reset；設計另外的 latency-aligned live crossfade 模式，在過渡期對齊 dry/wet 並保有必要的歷史。不得偷偷降低 spatial 強度或在 hard bypass 偷混訊號。
- Gate：動態切換 amount/EQ/profile + seek/EOF 零值/非零 pulse 測試；單調 position 的語意和延遲改變規則，檢查舊曲樣本不漏入新曲、短塊尾端一致、hard bypass bit-identical，轉場殘差與主觀聽測分開。

## B-06　P2 — 剩餘穩態配置與固定最大 FFT（CODE-ONLY + 局部 VERIFIED）

| 位置 | 熱點與可選優化 |
|---|---|
| `engine.py:402,414` | frame.copy() + tobytes() 每次 block 兩套 PCM 配置；先保留安全 ownership，後續評估可寫 array/memoryview 或 caller-owned PCM scratch；不得把原始來源分析改成 DSP 後訊號。 |
| `core/dsp.py:53–61` | mean(axis=1) 配置 mono 每塊；可在 analyzer.prepare 配 mono buffer、np.add/reduce out=，依 size view。 |
| `core/eq.py:248–255,290–304` | 固定最大 FFT，rfft/乘頻譜/irfft/astype 每聲道每 block 建工作陣列；準備複數/實數 buffer，用 out= 及 copyto；先驗證與原 convolution oracle 一致。 |
| `core/spatial.py:538–548,693–745` | covariance eigenvalue、權重、render、normalization/makeup 多個數值陣列；逐 hop 工作區化（勿改 estimator 數學），針對 FFT output slice 不連續情況 profile。 |
| `core/reflections.py:403–433,449` | arange/mod/advanced indexing/echo/mix/cast 循環配置；以兩段 ring slice 搬移、預配置索引/echo/mix out=，保持跨塊連續、聲道交換、方向 sign。 |
| `core/dynamics.py:319–326` | OutputMeter abs 與比較 mask 每塊配置；預配 meter scratch 或以單通路 native 統計，保留 peak/clipped count 精確語意。 |

NumPy 2.x 支援 FFT out=，但這不保證庫內部 workspace 全部零配置；目標是經量測有價值的 frame-sized temporaries，而非為 Python 小物件增加難維護代碼。現有 limiter/reflections/Spatial 部分 FFT 已重用，是應保留的優點。

隔離試驗（非 AGENTS 權威 device benchmark）：locked env，`AudioEngine._process` 直接處理 fixed-seed uniform PCM bytes，12 暖機、60 sample/格，使用 bench_callback.install_chain（Spatial/full binaural=True），無解碼/QML/真實裝置。同一條鏈未降級。共用 VM 噪音故只列中位數，不以 tail 評判產品。

| rate | frames | none p50 ms | EQ p50 ms | spatial binaural p50 ms | full binaural p50 ms | full / block period |
|---:|---:|---:|---:|---:|---:|---:|
| 48k | 256 | 0.020 | 0.574 | 0.338 | 0.543 | 10.2% |
| 48k | 2880 | 0.038 | 0.685 | 1.058 | 1.243 | 2.1% |
| 96k | 256 | 0.008 | 0.438 | 0.183 | 0.735 | 27.6% |
| 96k | 5760 | 0.065 | 0.943 | 1.434 | 2.164 | 3.6% |
| 192k | 256 | 0.011 | 1.085 | 0.224 | 1.592 | 119.4% |
| 192k | 11520 | 0.126 | 2.193 | 3.022 | 4.460 | 7.4% |

此矩陣只提示短塊/高取樣率固定 FFT 的候選問題，256 是否是真實端點的 framecount 尚未證實，不能宣稱 192k 播放必定失敗。不同鏈與樣本時序/同機干擾可能使數值不單調。候選比較：現有 overlap-add 最大 FFT vs 固定小 partition + overlap 或準備少數 FFT size classes；需同時看 operation count、固定常數、尾端、額外 buffering latency、轉場與 R3 目標，不以 microbench 贏過便接受。

## B-07　P1 驗收阻礙 — Benchmark 不能完整度量 deadline（CODE-ONLY + VERIFIED）

- `tools/bench_callback.py`（L8–12,29–39,96–104） 自述只量 _process、無 QML。未涵蓋 decoder/I/O、等待進入 Python callback 的 GIL、CFFI/native copy、完整 GUI/metadata/endpoint、冷啟動第一回呼或切歌設備 churn，所以是回呼中段的診斷之一，不是完整 end-to-end service time。
- `tools/bench_callback.py`（L127–148,170–181） 對所有 block 用最小 frames 算 deadline；EOF 短 PCM 或大小混雜時將大塊耗時除以短塊 period，誤報比例。若 frames=0 還有除零可能。應在 native 邊界保存 requested_frames、實際輸出 frames、時間戳，計算每塊 elapsed/當塊 period 分布；與真實排程 underrun 狀態分開。不能以 padding 迎合基準。
- `tools/bench_callback.py`（L297–325,364–390） offline 只要求 count > 暖機而非達 target 即可往下報；pressure 額外 pump 也可能寫進計時陣列預留的 16 slots，污染量測。device watchdog 只監測 degraded/finished/總數，decode fail 或 start/seek fail 呈不進展可永久掛住；需要 elapsed/last progress deadline 與失敗退出、驗證資料足量、隔離計時/pressure pass。
- `tools/bench_callback.py`（L193–225） net blocks 與 GC gen0 collections 不是 ndarray/原生配置次數；CPython 3.11 cyclic GC 以 net tracked allocations 等條件觸發。鎖定 NumPy 實測 gc.is_tracked(np.empty(1_000_000,float64)) → False；tracemalloc 對同樣配置的 peak 約 8,000,112 B。故`零 gen0/零淨 blocks` 不等於無大量短命 ndarray；以 allocation profiler/NumPy tracemalloc domain（留意 native allocations 覆蓋不全）獨立計量，避免將 profiler 對即時 timing 的干擾視為產品數字。
- 建議新增 benchmark report schema：SHA、硬體/OS/backend/endpoint、rate、framecount histogram、chain、profile、UI mode、decoder/file/存儲、warm-up 與 steady 分開、每次 p50/p95/p99/p99.9/max、配對 deadline ratio、overrun/underflow、分析 drop、peak/RSS/alloc count/bytes、重複 trials。既有 time budget mean≤10%、p99≤25%、max≤50% 仍維持正式判準，另加真實 deadline miss=0；若預設或極限設定超標誠實 HOLD，不放寬門檻。
- 真實驗收：Windows/macOS，每個 block sizing 先從實際驅動收集，再用 10k callbacks×至少 3 份不同負載（空 UI、完整動效/UI、背景硬碟與切換）比較；profile normal/full、HRTF 實測、開關/volume 變動、EOF/seek；缺音訊設備環境只能跑 correctness/中位數 smoke gate。

## B-08　P2 — UI tick、metadata 與端點路徑造成的競爭（CODE-ONLY）

- `player.py:690–708` 無條件 drain metadata、analyzer.tick、spectrum.apply、frameAdvanced；`analyzer.py:141–155` 每幀計算最新 FFT，即使暫停/mini/隱藏。UI reviewer 交叉確認 MotionController.note_frame 未接真實 render frame clock，不適合用 60Hz tick 當自動品質降級訊號。
- `metadata_loader.py:24–49,51–58,78–94` requests/results 無上限，take_ready 一次 drain 所有；`player.py:608–646` 主執行緒寫模型/cache；`library/store.py:113–131` UI timer 同步序列化整份 JSON；`player.py:462–473,516–522,678–683` 同步掃描音樂庫，網路資料夾可阻塞 UI。這些不是 callback 內直接執行的工作，但會影響 GIL、queue、I/O 及 UI 被鎖的時間。
- `quality.py:143–163,165–198` UI 每兩秒 query endpoints、同率不 emit outputRateChanged；`engine.py:198–211` lazy default PlaybackDevice 不帶 device ID、保留至 teardown；`player.py:685–688` 只處理 rate。若 OS/backend 不自動 reroute，同率 endpoint 替換易造成報告/真實出聲不一致；與 Governance 交叉確認需實測，不能由程式碼斷言真實 Windows/macOS 失敗。
- 修法：分析/quality feed 與繪圖 clock 分離；paused/不可見時降低工作至必要狀態，播放時仍收 source quality；MetadataLoader 有界 work/result queue、generation 與分時 UI drain，cache 建 immutable snapshot 於 worker atomic write，避免舊快取覆新。endpoint 查詢主執行緒時間量測，欲轉 worker 須遵守 COM/CoreAudio ownership；從 endpoint identity/format 狀態轉換處驗證「真的已換裝置」，不要僅 toast。
- Gate：100、1k、10k songs、本地/人工慢 stat/讀檔、metadata 來回切 playlist、paused/mini/遮蔽、UI frame time p95/p99、首次 playable time、callback deadline，兩同率 endpoint、格式改變、藍牙 A2DP/HFP、拔除/回插實機。

## B-09　保留的優點和架構決策

- `dsp_graph.py:256–305` 預配置 workspace、整條成功才提交；降級只發旗標，保留原始輸入。不可為減少 memcpy 改成任何級失敗時已被部分處理的 output。
- `dsp_graph.py:161–210` 不變 tuple + reset epoch，避免 UI 每格滑桿重配正在跑的 buffer；`eq.py:216–244,274–288` immutable spectrum snapshot；應繼續擴展為完整 graph publication 而非再導入大範圍 mutex。
- `engine.py:431–481` 預配置 volume ramp、跨短 block 延續為合理做法；新串流 mute/volume 起始正確，不要因效能換成無斜坡。
- `metadata_loader.py:1–5` 主執行緒獨占 Qt 模型的原則正確；cache 背景設計仍要保持資料與 UI 分離。
- `dsp_graph.py:111,224–229` 永久 prepared cache 保留歷史物件；當前 AudioFxController 固定五個 instance，不會因此正常產品無界增長，不應誇大成現役 memory leak。如果日後插件動態新建處理器，需 generation retire/引用釋放，勿未量測便引入不必要回收機制。
- `audio/__init__.py:13–15` 仍說 callback 完全不做 FFT，與真實 DSP 回呼不符；建議同步更新架構說明，保留「分析 FFT 在 UI」正確範圍。

## B-10　Rust / native 最小遷移方案（有條件 GO）

| 方案 | 可解決 | 解不了／代價 | 裁決 |
|---|---|---|---|
| Python+NumPy 工作區優化、移除阻塞、錯誤狀態修正 | 主要正確性、frame allocations、可避免的固定運算、UI 競爭 | callback 仍由 Python 驅動，GIL 與 native decoder I/O | **先做** |
| 只移植實測最熱的一個 deterministic DSP kernel，以 PyO3 或 C ABI 無複製 block | bounded scratch、SIMD/FFT plan reuse、降低特定 kernel 呼叫成本 | 仍要進 Python callback；跨 FFI、wheel/ABI/授權與 Win/macOS bundle 負擔 | **當 device 指標支持才 POC** |
| native callback + bounded native PCM ring + worker decode/DSP，Qt 仍 Python | 從實時 callback 移除 Python GIL 與未界定配置、解碼 I/O | 大範圍 engine lifecycle/裝置相容性變更、音質 parity、部署/記憶體、調試與重構成本 | **只在已定位 tail 根因無法靠前兩級解決時** |
| 全量 Rust UI/播放器 | 不一定改善自然度或 deadline | 重寫整套 Qt Quick/封裝及已通過大量測試的軟體，風險遠大於已知回報 | **HOLD** |

POC 入口：先固定數學 oracle、版本和 manifest，保持 float32 I/O、聲道序/PCM 單位、prepare/reset/tail/latency、block consistency、錯誤化降級；native stage 以 contiguous owned scratch、無每回呼 allocation、單一 coarse FFI crossing 為目標，釋放 GIL 時不要碰 Python object 或可被其他執行緒變更的借用 buffer。新 backend feature flag / fallback，Windows x64 + macOS arm64 wheel/打包測試都通過；同一台實體機器 A/B 的 full-chain callback p99/deadline 顯著改善（在改動前以真實 baseline 訂最小改善幅度），且客觀 DSP/phase/true peak/聽測保持不變才進一步採用。不要只提供 Rust microbench 或以 Rust 語言安全性替代實時約束。

## 主來源（研究依據，非第三方性能宣傳）

1. miniaudio 官方手冊（裝置回呼、預填靜音、單生產者/消費者 ring buffer）：https://miniaud.io/docs/manual/
2. pyminiaudio 官方原始碼：https://github.com/irmen/pyminiaudio/blob/master/miniaudio.py 。版本會變，因此本報告關鍵容量、EOF 和 error 行為另以本地 uv.lock 指定的 1.71 的 `inspect.getsource` 實查，不能以 master 代替 pinned 依賴。
3. PortAudio 官方回呼指南（無上限操作與 mutex 的通用即時音訊設計約束；此處用作工程參照，AURORA 並未採 PortAudio）：https://files.portaudio.com/docs/v19-doxydocs-dev/writing_a_callback.html
4. NumPy 官方 thread safety：https://numpy.org/doc/stable/reference/thread_safety.html ；FFT out 參數：https://numpy.org/doc/stable/reference/generated/numpy.fft.rfft.html
5. CPython 3.11 GC 介面：https://docs.python.org/3.11/library/gc.html
6. PyO3 官方性能指南（native code detach interpreter thread state 以免佔用 GIL）：https://pyo3.rs/main/performance.html

以上只證明各 API 與設計約束，不證明 AURORA 真實音訊效能。實機、藍牙與外部化聽感的缺失依專案驗證契約原樣列為 MANUAL-VERIFICATION-REQUIRED。

## 附錄：無音訊裝置最小重現指令

於 repository root、`uv sync --locked --dev` 的虛擬環境下執行（臨時測試 WAV 會在 TemporaryDirectory 自動清除；不修改專案程式碼）。下列是上述關鍵結論的精簡重現，預期在此 SHA 出現故障結果，而不是成功 gate。

```python
import array
import inspect
import pathlib
import tempfile
import threading
import time
import wave

import miniaudio
import numpy as np

from aurora.audio.analyzer import RingBuffer
from aurora.audio.engine import AudioEngine

with tempfile.TemporaryDirectory() as td:
    path = pathlib.Path(td) / "tiny.wav"
    with wave.open(str(path), "wb") as output:
        output.setnchannels(2)
        output.setsampwidth(2)
        output.setframerate(48000)
        output.writeframes(array.array("h", [1000, 1000] * 160).tobytes())

    class FakeDevice:
        def start(self, callback):
            try:
                callback.send(1024)
            except StopIteration:
                pass

        def stop(self):
            pass

        def close(self):
            pass

    engine = AudioEngine(48000)
    assert engine.load(str(path))
    print(engine.pump(1024), engine.pump(1024), engine.take_finished())
    print(inspect.getgeneratorstate(engine._callback))  # GEN_CLOSED
    engine._device = FakeDevice()
    print(engine.play(), engine.is_playing, engine.pump(1024))  # True True 0
    engine.close()

    engine = AudioEngine(48000)
    assert engine.load(str(path))
    engine.stop()
    print(engine.path, engine.seek(0), engine.pump(1024))  # old path True 160
    engine.close()

    engine = AudioEngine(48000)
    assert engine.load(str(path))
    path.unlink()
    print(engine.configure_output(44100), engine._callback)  # True None
    engine.close()

engine = AudioEngine(48000)
def faulty_source():
    n = yield b""
    yield array.array("f", [0.2, 0.2] * n)
    raise miniaudio.DecodeError("injected decode read failure")

source = faulty_source()
next(source)
tail = engine._flush_tail(source)
next(tail)
engine._callback = miniaudio.stream_with_callbacks(
    tail, frame_process_method=engine._process, end_callback=engine._on_end
)
next(engine._callback)
engine._playing = True
engine.pump(32)
try:
    engine.pump(32)
except miniaudio.DecodeError:
    print(engine.is_playing, engine.take_finished(),
          inspect.getgeneratorstate(engine._callback))  # True False GEN_CLOSED
engine.close()

ring = RingBuffer(48000)
entered, release = threading.Event(), threading.Event()
times = []

def reader():
    with ring._lock:
        entered.set()
        release.wait(2)

def writer():
    start = time.perf_counter()
    ring.write(np.ones(2880, dtype=np.float32))
    times.append((time.perf_counter() - start) * 1000)

a, b = threading.Thread(target=reader), threading.Thread(target=writer)
a.start()
entered.wait()
b.start()
time.sleep(0.085)
print(b.is_alive())  # True — 故障注入，而非實際裝置時間測定
release.set()
a.join()
b.join()
print(times)  # 本次約 85.39 ms
```

容量案例可將上述 WAV 長度由 160 改成 48000 frames，使用 `AudioEngine(384000)` 載入後執行 `pump(23040)`。基線回報 decoder 容量 16384 不足，此測試不代表實際 384kHz 裝置一定會使用 23040 frames。
