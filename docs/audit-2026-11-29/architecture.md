# AURORA 應用架構、資料流與狀態一致性審查

- 基線：6ed0c321395f3f0e90140f6946e8224b9ffbd17c（PR #58 合併後）。
- 審查範圍：入口、播放控制／Qt models、metadata worker、音樂庫 scanner/cache、設定與路徑、歌詞、theme／ViewModels。
- **VERIFIED（isolated）** 為本組實際執行專項重現腳本；**CODE-ONLY** 為程式碼推論；**MANUAL-VERIFICATION-REQUIRED** 限裝置或 GUI 實機。同行實測明確歸屬其他組。以暫存 APPDATA、1–2 秒合成 WAV、Qt offscreen 及鎖定依賴 Python 驗證，未改產品原始碼，未開實際音效卡。非宣稱正式雙平台 gate 已通過。

## 總評

保留 Python／PySide6／miniaudio 架構。不可變 Track、Qt 主執行緒模型更新、stub + 背景 enrichment、平台 Adapter 隔離為正確方向；不足之處是缺乏統一的媒體狀態交易、檔案身份／世代、資料驗證與 I/O 預算。Python→Rust 不會解決這些邏輯問題，也不應混同音質 R3 研究。P1 為發行前需修核心功能；P2 為次階段修復；P3 待量測再評估。

## 10 輪實質研究、證據與驗收

### 第 1 輪：播放清單切換／曲目所有權（ARC-01，P1，VERIFIED）

定位：`src/aurora/bridge/player.py` L289–295、L477–506；`src/aurora/audio/engine.py` L213–220、L340–344。

stop() 拆掉裝置及 callback，卻保留 path/duration；clearPlaylist、removeAt 未重置 theme/lyrics/quality/position，也沒有 load 新選取列。切換音樂庫不應自動播放本是正確契約，現在 togglePlay 被舊 path 擋住。

**實測：**a.wav、b.wav、c.wav 均 1 秒，a 有 LRC：
- 先 _load(a)：currentPath=a.wav、engine.path=a.wav、duration=1.0、lyrics=True。
- loadLibraryPlaylist(b,c)：count=2、index=-1、currentPath 空、engine.path=a.wav、duration=1.0、lyrics=True、callback=None。
- 按 togglePlay：index=-1、playing=False。
- 重新加入/載入 a，刪目前 a：index=1、currentPath=c.wav、engine.path=a.wav、duration=1.0、lyrics=True、callback=None。removeAt 也沒發 playingChanged。

**修正／gate：**定義 EMPTY/LOADED/PLAYING/PAUSED/ENDED/FAILED；stop（保留曲目）與 unload（全清）明確分開。切換歌單後下次 Play 選首曲；刪目前曲目應依設計「卸載」或「載入相鄰曲目但不自動播放」，禁止 UI 指新曲而 engine 持舊曲。覆蓋空/非空、首/中/末/重複項、暫停/播放狀態，assert index/path/duration/position/lyrics/quality/playing 及 notify 一致。與效能組互證 stop/callback 語意、測試組建立狀態矩陣。

### 第 2 輪：失敗交易與 EOF（ARC-02，P1，VERIFIED＋交叉驗證）

定位：`src/aurora/bridge/player.py` L309–315、L575–591、L647–671、L710–711；`src/aurora/audio/engine.py` L171–196、L224–255、L303–317、L346–368、L483–486。

_load 設 index 後忽略 engine.load() bool；playIndex 忽略 play() bool；seek、configure_output 重建/開始播放失敗仍可回 true。「已對齊」toast 非真實裝置成功證據。實測有效 ok.wav + 文本冒充 broken.wav，點 broken 後 index=1、title=broken、engine.path=broken.wav、callback=None、duration=0、playing=False，toast 僅原先「已加入2首」，無錯誤提示。效能組查 pinned pyminiaudio 1.71 並 mock device 驗證自然 EOF 後 callback 已耗盡，app/裝置 running 有差異，再按 Play 會錯認 playing 或無效。

**修正／gate：**先準備候選 stream，成功才提交媒體狀態；若設備無法同時保有兩 stream，失敗時進明確 FAILED（可重試/還原），保留原因。EOF 事件必須有 media generation token；ENDED 重新 prime，PAUSED 續現有 generator，不無條件重建 native device。區分壞檔、裝置失敗、自然 EOF；自動跳壞檔次數有上限。故障注入 creation/start/seek/rate rebuild，repeat one/all/off，EOF replay；真實裝置初始化及 route 切換為實機 gate。

### 第 3 輪：持久化游標／導航（ARC-03，P1/P2，VERIFIED）

定位：`src/aurora/bridge/player.py` L398–408、L495–506、L647–676、L713–736。

persist 保存 index，restore 先過濾消失檔案；**實測** playlist=[missing.wav,a.wav,b.wav,c.wav]、current_index=2，原本 b.wav，還原卻 c.wav（上次位置也可能套錯音軌）。index=-1 按 Next 實際呼叫 playIndex(1)，跳過第一首；因 order.index 失敗後 position=0 再+1。CODE-ONLY：removeAt 無 bounds guard，模型拒絕負 row 但 controller 仍可改 index；增刪全量 reshuffle 對「不重複」語意無保證。

**修正／gate：**以持久化媒體身份、path + occurrence/entry ID 還原（同歌可加多次），先找原有效曲目再映射新 index；消失曲目明定選無或鄰曲且 position=0。Next 自無選取狀態選 order[0]；非法索引不改任何狀態。空歌單/重複/前後遺失/當前遺失/seek restore/不自動播放全部有 test；shuffle 行為另規定再修。此案例已傳測試組。

### 第 4 輪：平台與檔案身份（ARC-04，P1，VERIFIED）

定位：`src/aurora/library/store.py` L22–31、L65–75；`src/aurora/bridge/models.py` L175–193；`src/aurora/bridge/player.py` L462–474；`src/aurora/bridge/metadata_loader.py` L33–43。

快取 key 無條件 NFC+lower，mtime 取 int 秒；model 以 casefold/lower 更新/比對；目錄相同方式去重而 loader 用 normcase，各層不一致。Apple 官方建議假設路徑區分大小寫，APFS 可選 case-sensitive volume。Unicode 正規化不證明磁碟身份。

**實測：**建立 Song.flac/song.flac 同大小、同 mtime，p.samefile(q)=False；Cache.put(p) 後 get(q).path=p。Player 直接載入回傳 Track.path，可能播錯歌。PlaylistModel 含 a.wav/A.WAV，update_track(a) 回 (0,1)，兩列都被替換為 a.wav。檔案用 os.utime(ns=...) 同秒差 0.1 秒且大小不變後依然命中舊 title；另以新 size put，cache len=2（過時條目未移除）。

**修正／gate：**共用 PathIdentity，使用 stat identity（st_dev/st_ino 或 samefile）、保真原始路徑及 mtime_ns/size；不可靠 ID 保守用準確絕對路徑、不猜同名。區分搜尋 casefold 與磁碟身份。bumps cache schema，清過期條目、bounded prune；不能只用 sys.platform 判斷磁碟規則。測試同秒/同大小/不同 case、NFC/NFD 同名與不同名、相對絕對路徑、rename/replace。原 `tests/test_library.py` L281–286 無條件要求 NFC/NFD key 相同應改成真實檔案語意。Linux 重現已驗，APFS case-sensitive/Windows per-directory case-sensitive 須對應系統實測。

### 第 5 輪：資料 schema、原子存檔與錯誤降級（ARC-05，P1/P2）

定位：`src/aurora/library/store.py` L40–46、L87–132；`src/aurora/core/config.py` L94–166、L172–210；`src/aurora/core/paths.py` L54–76、L109–112；`src/aurora/library/metadata.py` L106–117。

**VERIFIED：**版本=2、tracks 內 path=123/title=None/duration_sec='wrong'/fmt.sample_rate='x'/channels=-2，cache.load() 返回 True，display_title 拋 AttributeError（dataclasses annotation 非 runtime validation）。key 與 Track.path 也未核對。Config.from_dict(playlist='abc',muted='false',shuffle='false',current_index=2) 回 ['a','b','c'] 且 muted/shuffle 的字串 truthy。APPDATA 指暫存常規檔，load_config/save_config 拋 NotADirectoryError：因 config_file()→mkdir 在 try 外，違反「壞檔退回預設，不阻止啟動」。LibraryCache、covers_dir 同類。

**CODE-ONLY：**config/cache 固定 .tmp 檔名，多個 app process（file association）能同時寫入；os.replace 原子 rename 不等於隔離並發 writer，最後關閉仍可能覆蓋他人修改。cache exception cleanup 的 unlink 也可能拋 OSError。封面快取由 exists→write_bytes，讀者可遇半成品；內容相同的 worker/main 亦可能競爭。與治理組交叉確認 AGENTS.md 原子與 fallback 不變量。

**修正／gate：**共用純 stdlib unique sibling temporary + os.replace + 必要時 flush/fsync + cleanup suppress；核心不引 Qt；入口層若需多實例，採明確單實例/單 writer/QLockFile + IPC 協議（全進程共用 lock），或版本衝突合併；unique .tmp 不能解決 lost update。設定逐欄驗證、cache 逐項拒絕無效型別、非 finite 數值、key/path mismatch；資料目錄失敗以暫態 in-memory 執行並提示一次；封面原子寫+大小限制。故障注入 parse/mkdir/write/rename/unlink，多 process 競爭及崩潰測試，均用 tmp_path。

### 第 6 輪：背景 enrichment、錯誤及 stale-result（ARC-06，P1）

定位：`src/aurora/bridge/metadata_loader.py` L33–49、L60–97；`src/aurora/bridge/player.py` L593–638；`src/aurora/library/metadata.py` L154–201。

worker 例外沒 catch/finally；read_track 只捕 mutagen opening，後續 stat/metadata coercion/cache 仍可能出錯；_ensure_started 只見 _thread is not None 不看 is_alive。**VERIFIED 故障注入：**令 read_track('bad') 抛 RuntimeError，request(['bad','good']) 後 thread.is_alive=False、pending={'bad','good'}、ready=()；再 request(['later']) 仍未處理。另載入 ok.wav 後模擬 take_ready 回舊 Track(title='old')，_drain_metadata 即覆蓋新 title，無版本檢查；這證明 stale result 防護不存在，不宣稱任何普通檔已觸發所有例外。CODE-ONLY：若 stale track 更新 cover，quality/trackChanged 發送但 theme 未同步。

**修正／gate：**每項工作含 request ID、playlist generation、version(file identity+stat)，parse 前後核對、per-item catch/finally 移 pending、worker 可觀察錯誤並續下一筆。UI 僅接收最新合法 observation；cache 可由合法背景結果更新但不能污染顯示。避免已無需求的整張舊清單 backlog；current song 優先或 in-flight 協議，不能阻塞第一首。使用 threading.Event 確定交錯，測單首崩潰後其餘繼續、replace/read/drain、重加同路徑、切清單、shutdown deadline。保持 worker 不碰 QObjects。

### 第 7 輪：大型音樂庫與 I/O 預算（ARC-07，P2；非 regular file P1）

定位：`src/aurora/bridge/player.py` L400–408、L462–470、L510–522、L608–645、L678–691；`src/aurora/bridge/models.py` L108–121、L175–186；`src/aurora/library/scanner.py` L23–66；`src/aurora/library/metadata.py` L130–151；`src/aurora/library/store.py` L113–132。

CODE-ONLY：全庫 scandir/sort、cache stat（miss 再 stub stat）、_start_metadata 篩選、整個 JSON 序列化/寫入仍走 GUI 執行緒；external open 先 restore 全清單，遠端磁碟 N 次 I/O 仍可阻擋第一首。每個 enrichment 對全表 enumerate，n 首總成本接近 O(n²)，且每列獨立 signal；take_ready 不限每 tick 數量。PlaylistModel.data 每個 role 都建立全字典含 duration 與 URL。這是複雜度推論，非毫秒數實測。

**VERIFIED：**暫存目錄含 alias.wav→directory、dangling.flac→不存在目標、pipe.ogg FIFO，scanner 回以上三個，stub(alias.wav)/stub(pipe.ogg) 都非 None。未實際讀 FIFO，避免無界阻塞；POSIX 類含 macOS 需供平台實測。所有入口要排除非 regular file、目錄與 dangling link，明訂 symlink policy。

**修正／gate：**掃描/持久化 IO 搬 bounded worker，UI 每 tick 依測得預算（初始提案 4ms）分批，model identity→row index、相鄰變更合併 signal；避免對全歌單同步 stat 阻擋 external open。使用 is_file / stat.S_ISREG 統一防護。1k/10k/50k stubs、注入慢磁碟和取消，紀錄 direct-open 首幀、restore、scan、drain/saving p50/p95/max、queue backlog、UI heartbeat；實體機權威數字另驗。若 JSON 全量仍瓶頸再評估 SQLite incremental update/transaction，非立即遷移。

### 第 8 輪：歌詞與媒體游標（ARC-08，P2；畸形 offset robustness）

定位：`src/aurora/bridge/player.py` L318–327、L704–709；`src/aurora/bridge/lyrics.py` L63–93；`src/aurora/core/lrc.py` L70–92、L95–114。

**VERIFIED：**a.wav 2 秒，LRC 行 [00:00.1]、[00:01.0]；paused seekTo(1.5)，_tick 後 position=1.5 但 lyrics.activeIndex=-1（預期1）。seekTo 已立即設 _position，下一 tick 認為無變更不更新歌詞，restore 同理。解析 1000 位數 [offset:999…] 後 active_line_index() 拋 OverflowError、畸形歌詞契約只防 parse。每次 bisect 前重建所有 line timestamps，O(n) 而非預期 O(log n)；重複 timestamps、逐字亂序需定義。純文字 USLT 目前會被 parse_lrc 丟棄，README 僅承諾 LRC 故列功能候選非 P1。

**修正／gate：**統一 position publish，seek/load/restore/EOF 一處同步 lyrics；offset 限合理幅度、預計算不可變有序 timestamps；define blank/unsynced/repeated words。paused seek 前後、恢復、首句 0s、點歌詞、極端 offset、亂序／重複標籤及 DSP latency 變換；真實硬體同步另測。回傳實證給 UI 與測試組。

### 第 9 輪：QML 配置權威與音效通知（ARC-09，P2）

定位：`src/aurora/bridge/player.py` L237–242、L336–340、L445–460；`src/aurora/bridge/audiofx.py` L258–303；`src/aurora/qml/Main.qml` L758–768、L777–810；`src/aurora/__main__.py` L41–93、L185–186；`src/aurora/core/config.py` L34–44。

CODE-ONLY：limiterEngaged 以 eqChanged notify，而 poll 只處理 degraded reason，callback 使 limiter 作動不保證更新 UI；latencyChanged 僅 _rebuild 比較 frame count（before 或已讀新狀態），rate/degrade 變化未通知。configured/effective HRTF 與 graph active 要區分。setVolume 解除 mute 未同步 config.muted 直到 _persist（立刻改 mini 存設定可能留舊值），setFontScale 無 finite guard、setOpenPanel arbitrary str 要 reload 才 sanitize。QML root openPanel:player.openPanel 被 imperative assignment 解除 binding（官方 Qt 文件），進 mini 清 panel 回寫 config，暫存 panelBeforeMini 重啟丟失。geometry.is_placed x/y>=0 排除合法左／上螢幕負座標；normal minimum 無條件套到 mini/小螢幕。**UI 組 VERIFIED** offscreen 800×800：mini 原 540×180，restore 後 880×700、x=-80；退出 mini 到 1180×760，panel 回 playlist。

**修正／gate：**persistent normal panel/rect 與 transient mini/fullscreen 分離，rect placement optional 而非負座標；readonly binding + command slot 單權威。dirty/debounce/save policy，有限數字與 enum 即時校驗。UI tick 比對 effect ActiveSnapshot（latency/limiter/HRTF/degrade）再發 Qt signal，callback 不發 signal。Qt signal spies 驗 limiter 作動/降級/rate change、profile fallback、mini restart、合法負座標/小螢幕；UI 視覺仍需人工。

### 第 10 輪：音質 provenance、端點與整合（ARC-10，P2）

定位：`src/aurora/bridge/quality.py` L143–198、L200–229；`src/aurora/core/quality.py` L44–69、L96–106、L133–190；`src/aurora/audio/engine.py` L245–263、L271–299、L393–406；`src/aurora/audio/analyzer.py` L134–150；`src/aurora/library/metadata.py` L35–36、L120–127、L162–201。

stream_file 已轉 engine rate/stereo，再 mix_to_mono 做截止量測；DSP 尾端補零也送 analyzer。報告應清楚「解碼後、處理前、可能已重取樣」，而非原始源證明。**DSP 組 VERIFIED**（本組挑戰反相抵銷後所得同行證據）：48k stereo L=.2*sin1k+.2*sin20k，R=.2*sin1k−.2*sin20k；8 s、46 FFT windows，cutoff 1083.984 Hz、suspected_transcode=True；同相 case 20080.078 Hz、suspected=False。反射 latency=0 但 impulse tail 到 1360、EQ FIR latency=511 但 tail 到1022（同行實驗）；不可只靠 latency_frames 宣稱完整 tail，source analyzer 應排除 padding。

改善 channel-wise power sum/mean，visualizer 保持 mono；來源、container codec、source PCM bit-depth（有損不等於16-bit）／decoded float32 分開；lossless 不只副檔名，量測 cutoff 與來源「疑似」用不同 confidence，不能以音質 star 的工程扣分當聽感客觀數據。endpoint None 仍可能滿分；狀態不明應明寫未知。加 stereo anti-phase、短檔、低能、重取樣、多聲道、輸出溯源測例。

端點同 rate 但 ID 變不觸發 configure_output，報告 default endpoint 不代表 native device 一定已接至它；**MANUAL-VERIFICATION-REQUIRED** Windows/WASAPI、macOS/CoreAudio 同 rate USB/BT切換/拔除確認 active route，區分「系統預設」與「實際引擎連線」；效能及治理組處理重建 transaction/native 行為。

## 實作順序與驗收策略

1. 媒體狀態機、世代事件與恢復／seek（ARC-01/02/03/08）；不改 miniaudio.stream_file、不讓 callback 發 Qt signal。
2. 一致 PathIdentity、cache schema v3（提案）、資料型別與 IO fault 防護（ARC-04/05/06）；不遺失原音檔／播放清單。
3. 有界 worker、GUI 資料批次與音樂庫 benchmark（ARC-07）；有證據再 SQLite 或 Rust。
4. ViewModel 狀態通知與 provenance（ARC-09/10）；不以 CI green 宣稱聲學實測提升。
5. 每項依 AGENTS 規則 ruff+mypy+相關 pytest、bridge/QML 全 pytest + offscreen gate、需要時雙平台 frozen build；音訊設備/installer/視覺/實機時序必獨立 gate。建議增設 test_player_state_machine.py、test_cache_identity_faults.py、test_metadata_races.py、test_lyrics_controller.py；不為過測試而放寬不變量。

## 官方技術研究依據

- Qt QAbstractItemModel thread safety / incremental fetch：<https://doc.qt.io/qt-6/qabstractitemmodel.html>，<https://doc.qt.io/qt-6/qtquick-models-threadedfetchmore-example.html>。worker 輸出純資料、主緒更新 model。
- Qt QML property binding：<https://doc.qt.io/qt-6/qtqml-syntax-propertybinding.html>。JS 賦值可能解除 binding，避免雙重權威。
- Python 3.11 os.stat/st_mtime_ns/os.replace：<https://docs.python.org/3.11/library/os.html>。timestamp 實際精度依檔案系統。
- Python tempfile：<https://docs.python.org/3.11/library/tempfile.html>。unique sibling temp 避免固定檔名競爭。
- Apple APFS 路徑：<https://developer.apple.com/documentation/technologyoverviews/files-and-directories>，<https://support.apple.com/guide/disk-utility/file-system-formats-dsku19ed921c/mac>。case-sensitive volume 存在。
- Qt QLockFile 與 QSaveFile：<https://doc.qt.io/qt-6/qlockfile.html>、<https://doc.qt.io/qt-6/qsavefile.html>。作協議/原子存檔設計參考，不讓 core 倒依賴 Qt。

## 實際同儕討論記錄（10 項交流／整合）

1. 效能組挑戰 stop 保留 path；本組查 Player 關係、用 WAV 驗；回傳 clear/switch/remove。
2. 本組問自然 EOF replay/PAUSED；效能組回覆 pinned 1.71 generator 與 running 差異，整合 ARC-02。
3. DSP 組詢問 tail 與 analyzer contamination；本組確認源量測契約並建議區分 tail/latency；DSP 組以 impulse 證明。
4. UI 組提出 mini 恢復與 panel 持久化；本組查 Config/geometry 負座標與 normal rect 權威，回傳修正方向。
5. 本組向測試組送 state matrix 缺口、NFC/NFD 測例矛盾；測試組回應故障矩陣及 filesystem-sensitive identity。
6. 本組向治理組送固定 tmp、多實例、mkdir 例外；治理組確認 AGENTS 約束，後續回傳實際 NotADirectoryError 及 endpoint-rate 問題。
7. 本組將 paused seek、初始 Next、clear/remove 實測送 UI/測試，提醒 latency/limiter property notification。
8. UI 組回傳 mini 540×180→880×700 的實測，ARC-09 區分本人靜態與同儕實測。
9. 本組向 DSP 組挑戰 mono anti-phase 與 resampled provenance；DSP 組回傳反相20kHz量測數字及非有限 PCM 問題。
10. 最後整合官方 Qt/Python/Apple 研究、實際重現與同儕挑戰，將 P1/P2、裝置限定與遷移評估分列。本組未改產品程式碼或聲稱音質提升。
