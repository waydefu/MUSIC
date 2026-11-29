# F 組｜工程治理、供應鏈、平台介面與發行審查

- 基線：`6ed0c321395f3f0e90140f6946e8224b9ffbd17c`（PR [#58](https://github.com/waydefu/MUSIC/pull/58) squash merge，2026-11-24）；審查日 2026-11-29。
- 範圍：CI、鎖檔、Dependabot、打包/installer、Windows COM 與 Core Audio、macOS HAL、Bluetooth 推定契約、文件與發行追溯；不改程式、不發布 Release、不改 GitHub 設定、不執行安裝器。
- 證據：VERIFIED＝本輪隔離重現或實際讀到遠端原始證據（不代表 Windows/macOS 實機測試）；CODE-ONLY＝程式推理；MANUAL-VERIFICATION-REQUIRED＝裝置/實際安裝或視覺；BLOCKED＝權限/環境不足。公開報告不包含漏洞利用步驟、敏感資料，涉安全影響依 [SECURITY.md](https://github.com/waydefu/MUSIC/blob/6ed0c321395f3f0e90140f6946e8224b9ffbd17c/SECURITY.md) 私下通報。

## 1. 裁決與既有強項

**主分支有可信的跨平台自動化基礎，但發行與端點資訊品質仍不能等同綠燈。** 建議保持目前產品主線、不推翻 PySide6/miniaudio 架構，先修正平台診斷的客觀錯誤、釘住治理及發行門檻；不要把新依賴版本升級、修正聽感和換語言混在同一 PR。

強項：Action commit SHA pinning、`contents: read`、checkout 不保留 credentials、PR 新舊 run 取消、雙平台 CI、鎖定同步、版本化 PyInstaller warning allowlist、例外不因版本升級永久放行、Apple Silicon 明確 arm64/Info.plist/簽章/symlink 檢查、BOM/CRLF 測試、平台介面降級、非提權 HKCU 檔案關聯、文件指向 gate。這些應保留而非為變綠而放寬。

### 實際遠端驗證（非本輪 Windows/macOS 實機）

實際讀取 PR #58 最終 head `6995971f942e8444a531c91666930c362e441f58` 的 [CI run 45347376210](https://github.com/waydefu/MUSIC/actions/runs/45347376210) jobs 與原始 log，而非 PR 內先前取消的 f8a7527：

| Gate | Windows（job 138285107985） | macOS（job 138285108306） |
|---|---:|---:|
| Ruff | PASS | PASS |
| mypy | 47 來源檔，0 errors | 42 來源檔，0 errors |
| pytest | 695 passed / 2 skipped / 3 deselected；19.14s | 671 passed / 1 skipped / 3 deselected；27.35s |
| branch-enabled combined coverage | 93% | 93% |
| QML offscreen、鍵盤 smoke | PASS，實跑 | PASS，實跑 |
| frozen bundle | PASS，實跑，adapter Windows | PASS，實跑，adapter macOS、arm64/resources/symlinks |

Coverage 合計 2,879 statements、140 miss、602 branches、99 partial；非「每模組 branch 93%」。Windows 的 live endpoint test 因無預設輸出裝置 skip，並跳過 macOS HAL test；macOS 跳過 Windows endpoint 模組；兩者排除 3 個 audio tests。Dependency audit job 138285108314 成功，當時 31 packages 未發現已知漏洞或 adverse project status。這些是 2026-11-24 特定依賴及 CI SHA 的結果，無法證明 11/29 漏洞資料庫、授權、實機播放或自然度。

讀取 GitHub public REST `/repos/waydefu/MUSIC/rulesets`、`/repos/waydefu/MUSIC/rules/branches/main`：有效 `Protect main`（id 26752007）要求 PR、review thread resolved、最新 base 對齊、禁止 deletion/non-fast-forward；允許 merge/squash/rebase、0 個必要 reviewer；required status **只有 Windows、macOS**，未綁定 integration ID。沒有 tag ruleset。以上是實際遠端規則回應，不是只讀文件；未更動設定。最新版 Release [v0.2.0](https://github.com/waydefu/MUSIC/releases/tag/v0.2.0) tag `972958e7cced69f34870c2fbdd3cbf6783c37f64`，公開資產有 70,433,163 bytes 的 Windows zip 與 `.sha256`；未下載 EXE、未驗資產內容雜湊，不宣稱主分支修正在現有發行版。

## 2. 工程治理與可重現性

| ID／優先級 | 現況及證據 | 修正、完成門檻 |
|---|---|---|
| F01／P1／VERIFIED remote | CI dependency job 在 [ci.yml L38–50](https://github.com/waydefu/MUSIC/blob/6ed0c321395f3f0e90140f6946e8224b9ffbd17c/.github/workflows/ci.yml#L38-L50)，不屬於目前 required ruleset，Windows/macOS 不 `needs` 它；audit 失敗不一定阻止合併。 | 設為第三個必要檢查或固定 `final-gate` 嚴格彙總三者；必須以測試 PR 模擬任一 job failure/cancel/skipped，確定 GitHub 禁止合併；只限定 GitHub Actions 應用來源。保留雙平台驗證與 branch freshness，tag `v*` 防非授權重標及刪除；設定變動需管理權限，這輪不改。 |
| F02／P1／CODE-ONLY | [ci.yml L77–93](https://github.com/waydefu/MUSIC/blob/6ed0c321395f3f0e90140f6946e8224b9ffbd17c/.github/workflows/ci.yml#L77-L93) Windows 看整個 aurora tree；[L202–218](https://github.com/waydefu/MUSIC/blob/6ed0c321395f3f0e90140f6946e8224b9ffbd17c/.github/workflows/ci.yml#L202-L218) macOS 漏掉大部分 audio、bridge、library、core。動態載入、分析 dependency 與 runtime resource 可能由任何共享程式碼引入。`push` 到 main 也不觸發 frozen step；兩個 job 在 schedule/dispatch 才無條件 frozen。 | 共用一份 fail-closed classifier，雙平台共享 src/data/build-tools 皆觸發；未知路徑保守 build；單元測試 path table、renames、diff error、base/head 情境；明確驗證 main push/tag release；保留 docs-only 省時間，勿對每次純文案重打包。 |
| F03／P2／VERIFIED lock inventory | [pyproject.toml L28–30](https://github.com/waydefu/MUSIC/blob/6ed0c321395f3f0e90140f6946e8224b9ffbd17c/pyproject.toml#L28-L30) 的 isolated build requires 仍有浮動 hatchling、editables 條件；tomllib 列舉 lock 32 entries（含本專案），沒有 hatchling；run audit 31 packages，無從證明 build isolation 完整鎖定。CI 部分 `uv run` 沒 `--locked`（ci.yml 124/145/148/163/176/239/255/268/284/293）。 | 使用 uv build constraint（依當前固定 uv 支援語意，檢查 --require-build-hashes）鎖 build graph；每個 gate 使用 UV_LOCKED=1 或 `--locked`，最後 assert git diff lockfile 空白；採原生 wheel/SDist inventory 與 SBOM；不要因「uv.lock 有 hash」就宣稱完整建置鏈可重現。 |
| F04／P2／CODE-ONLY | [ci.yml L103–139](https://github.com/waydefu/MUSIC/blob/6ed0c321395f3f0e90140f6946e8224b9ffbd17c/.github/workflows/ci.yml#L103-L139) 與 L220–251 fixture key 只含 OS 與產生器 hash；ffmpeg choco/brew 無固定版本，存在+非空不代表 decoder fixture 正確。Coverage threshold 80% 是 combined 而非關鍵 branch，未上傳可追溯 coverage/fixture manifest。 | 建立 fixture manifest(seed、FFmpeg/encoder version、duration、sample format、structure/content hash、generator+deps)；不因浮動工具或舊 cache 產生假穩定；分離 PR 與 release 信任範圍；CI 上傳 coverage XML/summary、關鍵模組 floor 與新增分支測試。採官方 Windows/macOS runner 影像與 Python patch 資訊的 manifest，不必為 patch 鎖死平台更新。 |
| F05／P2／VERIFIED remote + CODE-ONLY | `docs/CURRENT_STATUS.md` L8–29 把 #48 當最新，L99 說 #58 未合併；README L235–240 原有數字同樣落後（以上均指凍結基線；本輪根代理已著手更新）。AGENTS L130 說只改一個版本，但 tests/test_version.py L27–42 實際要求 pyproject/install.ps1 副本一致；已受測，不是靜默版本 bug。AGENTS/adapter doc/spec 的「缺平台實作自動降級」也已與 selector L37–46 無 catch 的程式不符。 | 更新唯一權威狀態頁、最新 SHA+真實 run、audit 與 release 狀態；歷史紀錄不改舊結論；version gate 保留或整合 Hatch dynamic version+發行 stage 生成 installer version（記錄副本策略）；docs test 補檢查 ADR/狀態過期對應 schema；平台選擇器區分未知平台 vs 支援平台匯入故障，不聲稱必定 NullAdapter。 |

### 依賴更新順序（目前不合併）

#56 Ruff、#57 miniaudio 1.73、#60 coverage、#61 PySide6 6.12.0 為父代理查到的開啟 PR。先單獨驗證低風險 tooling PR（Ruff、coverage），比較新增規則/coverage 變化，不能降門檻；再先固定播放 lifecycle callback regression，獨立評估 #57 的 Unicode 路徑、EOF/seek、裝置斷開、格式協商及 callback `--device`；#61 最後獨立重新生成/比對 shader、雙平台 frozen build、真實 D3D11/Metal 外觀和 keyboard gate，`pyinstaller_gate.py` L16–53 的 6.11.1 限定 warning 必須重新調查，不直接放寬版本。安全修補可前置但同樣要重新跑各 gate。新 PR 只能代表 Dependabot 能開出該次更新，不能宣稱全部 upstream 狀態已修復。

## 3. 原生平台介面與裝置診斷

| ID／優先級 | 證據與風險 | 驗收 |
|---|---|---|
| F06／P1／VERIFIED isolated + 官方規格 | Windows [endpoint.py L148–162](https://github.com/waydefu/MUSIC/blob/6ed0c321395f3f0e90140f6946e8224b9ffbd17c/src/aurora/platform_win/endpoint.py#L148-L162) 對 S_FALSE（COM 已初始化但本次成功）不 CoUninitialize，違反 Microsoft 要求每次成功初始化均要配對；QualityController L61–67、143–163 持續輪詢累積 COM reference。其他未知初始化失敗仍 `yield`。本輪 AST 隔離原函式注入 fake ole32：0→Uninit 1；1→Uninit 0（應為 1）；RPC_E_CHANGED_MODE→0；E_FAIL→0 但仍進入 body。 | S_OK/S_FALSE 各恰一次 CoUninitialize；RPC_E_CHANGED_MODE 沿用既有 COM 不 uninit；其他失敗明確返回空快照；分別注入成功、錯誤與 body exception 的 deterministic Win tests。真機長測 Qt STA/COM polling 及裝置變更，不只測函式。 |
| F07／P1／VERIFIED isolated + 官方 WAVE 規格 | Windows [endpoint.py L204–225](https://github.com/waydefu/MUSIC/blob/6ed0c321395f3f0e90140f6946e8224b9ffbd17c/src/aurora/platform_win/endpoint.py#L204-L225) 不區分 wValidBitsPerSample 與 container bits，不驗證 extensible cbSize、完整 subtype GUID 或 bits/block align。隔離測試：24 valid / 32 container →32 bits；截斷 18-byte extensible 仍回 AudioFormat；0-bit PCM 亦照收。音質面板深度品質可錯報，雖不直接是音訊解碼 bug。 | 改為健全的 WAVEFORMATEXTENSIBLE PCM/IEEE float parser，未知 subtype/損壞一律 None；描述 container 與有效精度、不要將未知格式當無損。加入官方結構 fixture：24/32、20/24、float、non-PCM subtype、截斷、invalid cbSize/align，保留既有真實 registry fixture。 |
| F08／P1／CODE-ONLY + 官方規格 | Windows [endpoint.py L258–274](https://github.com/waydefu/MUSIC/blob/6ed0c321395f3f0e90140f6946e8224b9ffbd17c/src/aurora/platform_win/endpoint.py#L258-L274) 任意未知非空 enumerator 直接 WIRED；models L13–14 指 100% 判定、btcodec L216–221 以 MEASURED 顯示無壓縮。SWD/virtual/network/新 LE Audio 無法按這條規則下結論。Win11 A2DP/HFP 共用端點，microphone/communications stream 會自動切 profile 再 resample，名稱與 PCM rate 只能當線索。macOS L110–128 HFP rate/name heuristics 同樣不應等同確定測到協商 codec。 | 建立 known transport allowlist 與 `UNKNOWN`，區分 OS default、engine current device、physical/mix format、已確認 negotiated codec 與 heuristic。未知項不可變 ✓實測/星等 5；Win10 separated 與 Win11 unified、LE Audio、USB、virtual/unknown、macOS aggregate fixture；耳機同時開 mic/停止，記錄實際輸出與提示，驗不誤導。 |
| F09／P1／CODE-ONLY + 官方資料過時證據 | [bt_codecs.toml L20–43](https://github.com/waydefu/MUSIC/blob/6ed0c321395f3f0e90140f6946e8224b9ffbd17c/data/bt_codecs.toml#L20-L43) 假設 aptX Classic 只有 Qualcomm、優先於 AAC，且說 aptX Adaptive 非原生；Microsoft 官方 Windows 選擇順序為部分相容 Qualcomm 設備的 Win11 24H2 aptX Adaptive → Win11 AAC → aptX Classic (Win10 1507/Win11 21H2) → SBC。`btcodec.py` L78–95/L162–205 表預測不是實際協商；VID 只能證明廠商/候選，不能證明啟用特定 driver。`quality.py` L52 context 只讀一次，換藍牙 radio 後可能過時。 | 對照表新增官方來源/版本/最後查核日/能力條件，第三方 driver 不做排除式絕對陳述；支援範圍不足時回候選或 UNKNOWN；保留 INFERRED。以 build、known radio/capability、同時支援 AAC/aptX、unknown driver、24H2 fixture 驗證；用 Windows Bluetooth stack 的可靠診斷或實機確認才提高信心。 |
| F10／P1／CODE-ONLY + MANUAL | Windows default 與 active 兩次查詢，endpoint.py L347–354，切換時可不自洽；macOS adapter 已將 default 從同輪 active 選出（macos.py L130–140）。QualityController L145–156、165–198 只在 rate 差異達到確認輪數時通知更新；同 rate device 更換未明確重建 miniaudio device。若 miniaudio 自動 reroute 則可正常，不能憑此宣稱現有播放一定錯。另 macos.py L365–381 物理格式優先以 nominal rate 覆蓋 ASBD sample rate，且 L401–409 只取首個有效 physical/virtual stream；aggregate/multi-stream 的 format 可能只代表某 stream。 | 以統一 snapshot generation 讀取同輪裝置；核心保留 engine binding，區分 mix/physical/desired rate。Windows/macOS 兩個同為 48k 設備切換（playing/paused）、拔插、HFP→A2DP 回復、default id 變動、HAL multi-stream；檢查**實際**出聲位置、格式與 UI，不以預設端點名稱當證明。輪詢移至有世代標記的背景 worker（主 UI 只接 result、不觸碰 QObject）需先量主執行緒阻塞，而非拍腦袋大改。 |

補充：Windows `_query()` 在拿到 COM enumerator 後先掃 registry 再進入 try/finally（L347–354），`_VID_PATTERN` 允許非 hex 字元（btregistry.py L32、106–110）；低風險 defensive hardening：驗 hex、確保 native handle acquisition 至 release 全部置於範圍內。macOS HAL 有 property size、sample-rate/format bounds 與 CFRelease，值保留未知的做法優於猜測，保留這種 fail-closed 原則。

## 4. 封裝、安裝與發行

| ID／優先級 | 現況及證據 | 修正、完成門檻 |
|---|---|---|
| F11／P1／VERIFIED historical remote/repo | 現有 v0.2.0 tag 的 installer BAT raw GitHub blob 含非 ASCII 且用 LF；`tests/test_version.py` L60–83 記錄歷史 0.2.0 安裝腳本失效且已加 CRLF+ASCII tests，`.gitattributes` L10–12 已在主分支修正。待發布新版本，沒驗目前 zip asset 不說資產已被修好。 | 發行前在 clean Windows 10/11 兩環境以標準帳號、Unicode/空格路徑、雙擊 BAT 驗證安裝，檔案關聯現有預設不被搶占，cold-start 播本地 FLAC/MP3；用新版版本而非覆蓋歷史 tag。 |
| F12／P1／VERIFIED isolated | [make_release.py L133–162](https://github.com/waydefu/MUSIC/blob/6ed0c321395f3f0e90140f6946e8224b9ffbd17c/tools/make_release.py#L133-L162) 壓縮檔 verify 比對 entry 名稱；`--skip-build`（L165–186）免真正 bundle verify，L113–121 會先刪同名舊 zip 再寫；失敗也可能留不合格新 zip、舊 checksum。隔離 tmp synthetic archive 只放 12 個 required names 且每個 0 bytes，現 verify 回 0（不是實際發布物的證據）。CI frozen step 從未呼叫最終 release package 驗證。 | 避免直接覆寫既有發行輸出；stage 產物建置 SHA/tag/pyproject/lock/toolchain manifest、nonempty file/type and ZIP CRC、SHA256，從已驗證的凍結包解壓再跑 frozen verifier/音訊 fixture；完成才 atomic publish zip+checksum 並讓乾淨 VM smoke；`--skip-build` 必須驗證同版本、同 SHA 和包內檔案，或改名並標明「不可發行」。 |
| F13／P1／CODE-ONLY + MANUAL | [install.ps1 L72–88](https://github.com/waydefu/MUSIC/blob/6ed0c321395f3f0e90140f6946e8224b9ffbd17c/packaging/install.ps1#L72-L88) 先停止所有同名 process、刪舊安裝再 copy，未等完整 staged package；copy/磁碟/快捷鍵/registry 中途錯誤可留下半安裝；L146–150 呼叫 GUI exe 後固定 sleep 且無 exit code 判斷；[uninstall.ps1 L42–66、85–120](https://github.com/waydefu/MUSIC/blob/6ed0c321395f3f0e90140f6946e8224b9ffbd17c/packaging/uninstall.ps1#L42-L120) 多處忽略失敗、背景等待固定時間後仍印成功，無實際完成確認。 | staged sibling 進行驗證、找出目標 process 的實際 executable path 並 graceful close 保存資料，帶 rollback 的升級，明確等待 native process exit/錯誤，失敗列剩餘項、非零 exit；卸載路徑限制本應用、乾淨註冊與可重試卸載；Pester 在虛構 registry/path/exit 模擬失敗，再 clean VM 驗證 `-NoAssociate/-NoShortcut/-NoLaunch/-Purge`、Unicode/空格、權限拒絕、upgrade、保留設定、卸載完成；不在使用者機器執行 destructive script。其他 trust-boundary 細節依 SECURITY.md 私下查核。 |
| F14／P2／CODE-ONLY / release legal checklist | [make_release.py L99–110](https://github.com/waydefu/MUSIC/blob/6ed0c321395f3f0e90140f6946e8224b9ffbd17c/tools/make_release.py#L99-L110) 額外複製專案 LICENSE，未建立完整 dependency/license/corresponding source manifest；spec 會將 Qt/Python 等實體依賴打包，但實際二進位已包含哪些第三方 notice 未核驗。GitHub tag source 可追溯，不等於確認全套 GPLv3 §6 對應原始碼與各依賴 notice 義務已履行。 | 發行時列出 bundled runtime、版本與出處、third-party licenses/notices、SBOM、與該 binary 對應的 source/build/install/shader scripts；Release notes 提供確切對應 source 取得方式；檢查 HRTF/圖示/其他資料授權，尤其不可重新分發只允許自行下載的量測資料。Windows 正式發行前產物 provenance/attestation、checksum；個人 macOS ad-hoc 非 Developer ID/notarization，不對外稱已認證。法律合規仍需具資格人員核實，這是發行檢核建議，不是法律侵權判定。 |
| F15／P2／CODE-ONLY + MANUAL | [build_exe.py L155–190](https://github.com/waydefu/MUSIC/blob/6ed0c321395f3f0e90140f6946e8224b9ffbd17c/tools/build_exe.py#L155-L190) 以 PIPE capture 但 Popen 後先 poll，stdout pipe 如果大量輸出會阻塞子程序再 timeout；macOS verifier 已用 subprocess.run(timeout)。[build_app.py L97–137](https://github.com/waydefu/MUSIC/blob/6ed0c321395f3f0e90140f6946e8224b9ffbd17c/tools/build_app.py#L97-L137) 跨磁碟 .replace、collect/bundle 分步移，若第二步失敗導致部分產物留下，成功也留下空 staging path。 | 統一 bounded capture+timeout、完整 wait/reap；macOS 檢查 staging filesystem/destination、必要時同磁碟安全 copy 並驗簽，全部步驟成功才 publish，失敗保留明確診斷位置；針對跨 volume、write denied、partial move、large stdout 與 timeout 增加 isolated tests。這不是 AURORA 播放效能缺陷。 |

## 5. 跨組共識與 release go/no-go

- UI 組以 pinned PySide6 6.11.1 的 `pyside6-qsb` 在臨時路徑重生現有兩個 shader，與 committed qsb byte-identical；所以不聲稱目前存在 shader source/bytecode 差異。但 CI 不檢查 source/qsb parity 或 native backend rendering；#61 必須重新比對。Qt 官方說 ShaderEffect 是否支援取決於 graphics backend；offscreen load PASS 不是 D3D11/Metal screenshot 或 GPU performance PASS。
- 架構組證實 settings/cache 遇 app data 路徑異常未可靠 fallback 且多 process 寫入可碰撞；治理側與 AGENTS L67–68 不變量對照，應先修功能再收 deterministic gate，不因文檔承諾當作已實現。
- 效能組確認 engine 建立 default device 並持續持有，QualityController 同 rate id switch 不觸發 rebuild；不能在無物理裝置時斷言 miniaudio 自動路由失敗；同設備/異設備、rate、pause、disconnect 必須形成矩陣。
- 測試組取得並交叉核對遠端原始 job log；CI 93% 數據不可代替 unit contract 或實機。Windows absent default device skip 正是 COM lifetime 測不到的一個例子。
- No-go：未修 P1 裝置診斷中可重現缺陷、播放 lifecycle、發行驗證/installer 失敗保留策略前，不稱成品為「可安全升級」；這輪是研究報告，不自行切新版本。
- Go for next PRs：先切開小修 F06/F07（mock/格式/官方契約）；F08–10（endpoint/rate/codec，真機 matrix 分開）；F01–05（rules/pipeline/docs/tooling）；F11–15（發行/installer/clean VM）；依賴 PR 分離且每個 gate 綠再安排。自然度仍遵循 R3 單因子設計、跨曲風盲測，所有平台改動不得以「星等/參數/CI 綠」當音質證據。

## 6. 10 輪實際審查與討論紀錄

| 輪次 | 探索／交叉質詢 | 結論變化 |
|---|---|---|
| 1 | 讀 AGENTS、CURRENT_STATUS、CI、PR template 與 release tooling，凍結 SHA | 基準確定 #58 已進 main；狀態頁是 drift 不是最新證據。 |
| 2 | 查 PR #58 最終 head、run jobs、逐 job 原始 log，把 695/671、93%、skip 原因與 31 packages 結果回報 root/測試組 | 歷史取消 run 不當 final；真機端點仍缺測。 |
| 3 | 核對公開 ruleset 規則及正式 Release/tag；和 root 確認四個待合 Dependabot PR | 證實 audit 非 required、tag 無規則；把猜測提升為 VERIFIED remote；調整升級排序。 |
| 4 | 與 UI 組交換 QML/frozen gate、shader parity/真實 backend 質詢；UI 組驗證兩個 QSB 目前一致 | 不列假 shader defect，改列 CI parity/原生畫面門檻。 |
| 5 | 比對 Windows COM refcount 官方契約並 AST mock 四個 HRESULT | S_FALSE 缺配對已重現；P1、不能靠 CI 空端點測試。 |
| 6 | 交叉比對 Windows WAVEFORMATEXTENSIBLE/registry fixtures、macOS HAL format，隔離重現三個格式問題 | 區分 container vs valid bits 與格式可信度，不能將未知壓縮當 PCM。 |
| 7 | 對 Windows BT 官方 priority、24H2、unified HFP endpoint 規格重新研究；與 UI/architecture/performance 交換 default/current route 的證據 | 由「表看起來合理」改為明確資料過時；同 rate 裝置切換則保留 D-MANUAL，不武斷判失效。 |
| 8 | 與 architecture 確認 app data fallback、multi-process 競態，以及 AGENTS 的原子/降級承諾；與 performance 確認 endpoint poll 設計 | 不能用文件/adapter 既有名稱推斷實際行為；架構組擁有其原始證據，治理報告不重複誇大。 |
| 9 | 核對 Windows tag BAT raw、make_release synthetic ZIP regression、installer 交易/等待與 macOS build；primary uv/GPL/Qt/GitHub release 規格 | F11/F12 可查證；真實 ZIP、clean installer/cold-start 未驗。授權只列發行檢核，不做侵權判定。 |
| 10 | 綜整與其他組實證、把詳細驗證條件、依賴 PR 順序與阻擋分類交給 root | P1 先修正、P2 治理/追溯；不做 Rust/大重構、不混升級、不發布新 binary。 |

## 7. 一手資料（查核日期 2026-11-29）

1. Microsoft Learn, [CoInitializeEx](https://learn.microsoft.com/en-us/windows/win32/api/combaseapi/nf-combaseapi-coinitializeex) 與 [CoUninitialize](https://learn.microsoft.com/en-us/windows/win32/api/combaseapi/nf-combaseapi-couninitialize)：每次成功，包括 S_FALSE，成對解除。
2. Microsoft Learn, [WAVEFORMATEXTENSIBLE](https://learn.microsoft.com/en-us/windows/win32/api/mmreg/ns-mmreg-waveformatextensible)：container bits 與 valid bits/subtype semantics。
3. Microsoft Learn, [Bluetooth Classic Audio](https://learn.microsoft.com/en-us/windows-hardware/drivers/bluetooth/bluetooth-classic-audio)：Windows 版本/codec 順序、24H2 limited aptX Adaptive、Win11 unified endpoint 與 automatic HFP profile。
4. Microsoft Learn, [Bluetooth LE Audio](https://learn.microsoft.com/en-us/windows-hardware/drivers/bluetooth/bluetooth-low-energy-audio)：LE Audio 另有 stack、不可和 Classic A2DP/HFP 列表混為一談。
5. Microsoft Learn, [Start-Process](https://learn.microsoft.com/powershell/module/Microsoft.PowerShell.Management/Start-Process) 及 [PowerShell native exit code](https://learn.microsoft.com/en-us/powershell/module/Microsoft.PowerShell.Core/about/about_automatic_variables?view=powershell-5.1)：明確等待和 exit code。
6. Astral, [Locking and syncing](https://docs.astral.sh/uv/concepts/projects/sync/)、[Build constraints](https://docs.astral.sh/uv/reference/troubleshooting/build-failures/) 及 [Building distributions](https://docs.astral.sh/uv/concepts/projects/build/)：build-time graph 的額外約束與 hashes。
7. GitHub Docs, [Rulesets rules](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets) 與 [Artifact attestations](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations)：status source/gates、provenance/SBOM。
8. Qt, [ShaderEffect](https://doc.qt.io/qt-6/qml-qtquick-shadereffect.html) 與 [qsb](https://doc.qt.io/qt-6/qtshadertools-qsb.html)：backend 支援與 shader compilation。
9. GNU, [GPLv3 §6](https://www.gnu.org/licenses/gpl-3.0.en.html)：object code conveyance 與 corresponding source，需配合真實分發情境及各 dependency 授權檢查。
