# E｜QML、Qt Quick、互動、無障礙與視覺渲染專業審查

基線：`6ed0c321395f3f0e90140f6946e8224b9ffbd17c`（PR #58 已合併後）。所有路徑以 repo 根目錄為準，QML 下方使用簡寫 `Q = src/aurora/qml`，`A = Q/Aurora`。本輪不修改產品程式，僅提出可驗收的改善方案。

**結論：不建議僅憑現有 QML 綠燈宣布 UI 已完成驗收。** 現有元件化、自訂 Basic 樣式、集中動效 token、GPU 後製與離屏 gate 是良好的起點；但真實 Main.qml 的鍵盤、mini 模式、面板切換及提示佇列已有可重現問題；效能監測目前未連線；Reduce Motion 的承諾未完全落實。所列問題均未證明音質變差；音質仍需 DSP／聽測專業驗證。

## 1. 工具與證據

- Python 3.11.18、鎖定 PySide6 6.11.1；Linux 容器，`QT_QPA_PLATFORM=offscreen`、每次使用獨立臨時 APPDATA；不呼叫 `PlayerController.start()`、不開啟真實音訊裝置。使用真實 `Main.qml`、`PlayerController`、`MotionController`、QtTest 和 Qt meta-object，不只是獨立元件。
- VERIFIED（限定此環境）：執行重現、記載實際結果；不代表修補、完整 gate 或原生 OS 通過。CODE-ONLY：原始碼與官方規格推理；MANUAL-VERIFICATION-REQUIRED：D3D11、Metal、螢幕閱讀器、DPI／多螢幕、畫面、真實裝置交互；BLOCKED：未具備相應平台，不能評定。
- 檢查過 `AGENTS.md`、`Q/AGENTS.md`、CURRENT_STATUS、所有 QML 元件類型、`motion.py`、`__main__.py`、player／quality／audiofx bridge 接口、Qt smoke 工具、QSB 編譯工具。與架構、效能、測試、治理代理交叉交換結果，不將他人尚未執行的假設當實測。

## 2. 問題與具體修復驗收

| ID／優先 | 結論及位置 | 證據／影響 | 建議與可重現 gate |
|---|---|---|---|
| E01 P1 | 真實 Main 的 Space 快捷鍵搶走 focused IconButton。Q/Main.qml:906；A/IconButton.qml:26–35。 | VERIFIED：playlist 面板，focus 在可見的 folder 按鈕；Space 後仍 playlist，Return 後 library；0 QQml warnings。鍵盤／輔助科技使用者觸發錯功能，不能把獨立 IconButton smoke 當整合驗收。 | 在 control 加 focused `Keys.onShortcutOverride`，或依 activeFocusItem 明確限制全域 Space 等快捷鍵；建立真實 Main、Tab／Shift+Tab、Space／Enter 對照測試，每次只觸發預期 1 次，不觸發播放。搜尋 TextInput、輸入法、EQ/音量 Slider 方向鍵、Esc 亦須覆蓋。Qt [Keys](https://doc.qt.io/qt-6/qml-qtquick-keys.html)、[Shortcut](https://doc.qt.io/qt-6/qml-qtquick-shortcut.html)。 |
| E02 P1 | mini 模式重啟尺寸、正常視窗還原、面板持久化衝突。Q/Main.qml:39–49、770–807；`src/aurora/__main__.py`:41–80,83–93,185；`src/aurora/core/config.py`:34–43,61–66。 | VERIFIED：Config mini_mode=True、window=(20,20,1000,700)、open_panel=""；QML 完成為 540×180；Python restore 後 880×700、x=-80（offscreen 800×800）；退出 mini 為 1180×760 且 panel playlist，非原本 1000×700／正常面板。小工作區的最小尺寸大於可用空間；負座標多螢幕被 `is_placed` 判無效（CODE-ONLY）。 | 由一個 window state controller 管理 normal rect／mini rect／正常 panel，mini 隱藏不覆寫正常 panel；真正的 screen.availableGeometry 包含負座標；小工作區優先確保操作列可觸及、提供 compact layout，不能單純放寬根規則。模擬 800×800、1280×720、DPI scaling、多螢幕左右／上下、移除螢幕、mini 開關→關閉→重啟→還原，assert rect 合法及正常 panel 不變。Qt [High DPI](https://doc.qt.io/qt-6/highdpi.html)。 |
| E03 P1 | 無障礙並不完整。A/TransportControls.qml:50–143 中央播放鍵只有 TapHandler；A/SeekBar.qml:9–23,133–153、自訂 A/VolumeControl.qml:28–103 只有 pointer handler；A/LibraryPanel.qml:42–51,89–124、A/PlaylistPanel.qml:97–121,295–308、A/LyricsPanel.qml:90–129、A/EffectsPanel.qml:108–116、A/TitleBar.qml:84–102 有僅滑鼠的文字／列操作。A/IconButton.qml:22–29 預設 tooltip 空，現有呼叫端多無填中文名稱，並缺 toggle 狀態語意。 | CODE-ONLY（E01 已證明真實鍵盤缺陷）；核心播放、跳轉、歌單選取／移除、音效 reset、畫質等應可不使用滑鼠。Global shortcuts 只提供部分替代；hover-only remove 無鍵盤路徑。 | 以 Qt Controls 的 AbstractButton/Slider/ItemDelegate 保留使用者既有造型，或完整自訂 focus/Accessible role/name/state/action；加入中文明確名稱、選中狀態、工具提示、清單鍵盤導航／刪除確認。整個 Main 真實 Tab 序列及方向鍵驗收 + Windows Narrator／macOS VoiceOver。Qt [Accessible](https://doc.qt.io/qt-6/qml-qtquick-accessible.html)。 |
| E04 P1 | Reduce Motion 違反既定只留淡入淡出契約。Q/AGENTS.md:68；Q/Main.qml:378–384,643–662,880–900；A/Toast.qml:82–104；A/TransportControls.qml:59–132；A/IconButton.qml:52–61,84–112；A/CoverCard.qml:58–83,231–254；A/PlaylistPanel.qml:238–245；A/LyricsPanel.qml:117–120；`src/aurora/bridge/motion.py`:118–141,153–171。 | VERIFIED：reduce_motion=True 的 production controller 回傳 grainEnabled=True、particlesEnabled=False。其餘 CODE-ONLY：startup 仍 0.72→1.0 縮放、toast 仍位移、電影上下遮幅高度、hover／press 縮放、播放圖形旋轉、歌詞尺寸跳動。沒有減動態設定 UI，`setReduceMotion`、`followSystemMotion` 只有定義無 QML 呼叫；系統偏好初始讀取，執行期 OS 改變不重新取得。 | 建立真正三態（跟隨／減少／完整）設定；統一 motion helper，reduce 下將非必要 `scale`、`rotation`、`x/y` transition 移除，不只是縮短 duration/overshoot；中途切換時重置殘留傾斜、grain/pulse 與跑馬燈；保留本質必要的頻譜顯示，提供可關選項。QtTest 在設定啟用前後採樣位置／尺寸／旋轉，停用粒子與非必要無限動效，UI/OS 調整持久化；Windows/macOS native 設定實測。W3C [Motion from interactions](https://www.w3.org/WAI/WCAG22/Understanding/animation-from-interactions) 作參考，不宣稱桌面產品已符合整套 WCAG。 |
| E05 P1 | 面板關閉狀態與輸入不一致；slide 位移被 anchor 蓋掉。Q/Main.qml:310–359 對所有 panel 用 anchors.fill；A/EffectsPanel.qml:27–38；A/{PlaylistPanel,LibraryPanel,LyricsPanel,SettingsPanel,QualityPanel}.qml 同型。 | VERIFIED：reduce=true 切 effects→playlist；舊 effects open=False、visible=True、enabled=True（75 ms opacity≈0.66），仍是可互動 Item；normal motion test panel width=344.24，預期關閉 x=27.5392，實際 x=0（切換前、中、後皆 0），0 QML warning。可出現隱形或交疊控件搶焦點，實際點擊受害範圍需另驗。 | `enabled: open` 即時停舊面板輸入，保留 opacity 只做視覺 crossfade；activeFocus 新面板焦點管理；若保留滑入，用不與 anchors.fill 衝突的 Translate transform 或內層滑動容器。一次只一個 panel 可操作，驗證快速切六個面板、Tab、不誤觸舊控制器。Qt [anchors](https://doc.qt.io/qt-6/qtquick-positioning-anchors.html)、[QQuickItem opacity](https://doc.qt.io/qt-6/qquickitem.html)。 |
| E06 P1 | 通知佇列遺失同一事件迴圈內早到的提示。A/Toast.qml:14–29、79–108。 | VERIFIED：production Main，連續 `player.toast.emit("ONE")` → `"TWO"`，`_current` 立即從 ONE 換成 TWO，等待 150ms 仍 TWO；正在啟動的第一段動畫尚未使 bubble visible，第二次誤判空閒。因此連續音效降級與 HFP 等訊息可能遺失。 | `sequence.running` 或獨立 busy 狀態，FIFO、去重與上限，警示明確優先規則，動畫完成再開始下一個；同一事件週期 emit 三筆、快進動畫、交錯普通／警告測試，逐筆可觀測。 |
| E07 P1 | 動效自動降級與 FPS 顯示根本沒有接上。 `src/aurora/bridge/motion.py`:176–215；Q/Main.qml:146–148；`src/aurora/__main__.py`:156–193。 | CODE-ONLY：全庫 `rg 'note_frame|frameSwapped|afterFrameEnd|set_show_fps'`，`note_frame()`、`set_show_fps()` 只有定義，showFps 宣告 constant。VERIFIED：實際 QML 讀 fps 仍 0（1.5 秒）；但 offscreen FPS 非權威。45 FPS 降級 threshold 也依 60 Hz 假設，若修接線後直接使用會誤殺 30Hz／靜止／最小化情況；目前 sample 僅最後一秒。 | 在可 render 時取得 QQuickWindow.frameSwapped 或適當 render signal，跨 render-thread 只做安全記數，queued/coalesced 回 GUI thread；基於實際 refresh rate、活動視窗獨立暖機與取樣窗，排除靜止／minimized、過渡與背景；將使用者選擇和 runtime degradation 分開，手動改預設不靠永久寫低畫質。synthetic clock 與 render-event trace 測試，Windows/macOS 硬體 p50/p95/p99 frame interval + audio deadline 聯合測量。Qt [QQuickWindow](https://doc.qt.io/qt-6.11/qquickwindow.html)、[Scene Graph](https://doc.qt.io/qt-6/qtquick-visualcanvas-scenegraph.html)。 |
| E08 P1 | 不可信字串使用 Text.AutoText，音樂 metadata／歌詞／路徑可能被當作格式標記。A/MarqueeText.qml:27–34、Q/Main.qml:199–210,569–589、A/PlaylistPanel.qml:248–262、A/LyricsPanel.qml:108–120、A/LibraryPanel.qml:106–119、A/QualityPanel.qml:84–95、A/Toast.qml:67–74。 | VERIFIED：同一 Qt 版本純 QML harness，`MarqueeText {text: "<b>Artist</b>"}` 內部 label implicitWidth=32.14；`Text.PlainText`=76.03，證明字串被當成 styled text 而非原文；未執行任何網路或檔案存取驗證。Qt 官方警告不可信文字可帶 inline images；不得宣稱已驗證外部資源洩漏。 | 所有播放來源、歌詞、檔案與裝置字串明確 `textFormat: Text.PlainText`；必要的 HTML 自建且 escape；測試括號、角括號、Unicode、換行、長檔名、巨長 metadata，避免 parser 與 layout 負擔。Qt [Text 的安全說明](https://doc.qt.io/qt-6/qml-qtquick-text.html)。 |
| E09 P1 | macOS 介面誤導檔案關聯。A/SettingsPanel.qml:246–332；`src/aurora/bridge/player.py`:526–553；`src/aurora/platform/macos.py`:42–47、`platform/base.py` NullAdapter。 | CODE-ONLY：macOS 繼承不提供 file association 的 NullAdapter，設定仍展示 Windows 註冊與「設為預設」，失敗 toast 錯誤指向「防護軟體阻擋」。 | platform adapter 暴露 capability、對應 OS 正確文案，未知平台 disable/隱藏且明示不支援；Windows HKCU 原有安全規則不變。Mock Mac/Windows adapter 的 QML 可見性與 slot 呼叫，native 僅在乾淨機驗 installer。 |
| E10 P2 | 動效品質預設與實際 effect 不一致，隱藏模式仍無條件更新。 `src/aurora/bridge/motion.py`:28–56,118–149；Q/Main.qml:95–112,292–307,500–625,627–634；A/Backdrop.qml:57–79；A/PostStack.qml:6–7,30–50；`src/aurora/bridge/player.py`:690–703。 | CODE-ONLY：chromaticEnabled/depthOfFieldEnabled 無 QML 消費者，chromatic QSB 未被任何 QML 載入；mini 隱藏大型內容卻仍有 Backdrop+粒子，paused 的 normal 模式 grain 無限 NumberAnimation；hidden panels/spectrums 仍存在，player 每 tick FFT/energy 更新。PostStack 註解把 NumberAnimation 誤認 render thread，官方區別 Animator。 | 移除 dead features 或連接經過驗收之功能，避免把昂貴但無效果功能納入 perf 預設；依播放、視窗 exposed、顯示需求，分離訊號診斷與裝飾更新，不中斷音訊與 finished/metadata events。對獨立 time uniform 可試 UniformAnimator；先 profiling 再改，不能因 Rust 或宣告式動畫就假定變快。Qt [SceneGraph](https://doc.qt.io/qt-6/qtquick-visualcanvas-scenegraph.html)、[UniformAnimator](https://doc.qt.io/qt-6/qml-qtquick-uniformanimator.html)、[MultiEffect](https://doc.qt.io/qt-6/qml-qtquick-effects-multieffect.html)。 |
| E11 P2 | 視覺與縮放沒有適性佈局／視覺對照 gate。Q/Main.qml:20–28,170–211,362–495,637–665；A/SettingsPanel.qml:64–334、A/EffectsPanel.qml:147–235；A/QualityPanel.qml:90–96；A/ParticleField.qml:40–43。 | CODE-ONLY／MANUAL：電影模式黑遮幅在內容後繪製，上邊高度 9% 可覆蓋頂工具列（760 logical px、44 外邊距，遮幅約 64px，標題列 10–56px）；mini 仍可被全域 C/L/P/E 等 shortcuts 切換不相容狀態；高 fontScale 與狹窄 panel 下十段 EQ label、codec badge、settings 非 Flickable、高字級與亮封面對比均需驗。ParticleField Emitter 同時 anchors.fill 和 y/height，與「只從底部發射」註解衝突。 | cinema 留出安全區／可見退出方式，禁用不適用的 mini 快捷鍵，layout 根據可用空間折行/縮排，SettingsPanel 可滾動；各字級、長 metadata、0/20/10000 項清單、不同封面色；主要文字以 4.5:1、非文字控制相鄰色 3:1 作設計目標，不能把固定白色 opacity 當對比保證。Windows D3D11＋macOS Metal 原生 golden 截圖／人工對照（W3C [WCAG 2.2 reference](https://www.w3.org/WAI/WCAG22/quickref/)）。 |
| E12 P2 | 文案與權威狀態 drift。Q/AGENTS.md:25–31、A/Strings.qml、A/SettingsPanel.qml:80–100,246–332、A/LibraryPanel.qml:46–68、Q/Main.qml:830,862,874。A/Strings.qml:28–39 對「不會破音／更自然／定位精準」過度保證。 | CODE-ONLY：字體大小等 UI 中文硬編在多檔，與 single source 規則矛盾；Motion.qml 的 timing tokens 同樣有硬編散落。R3 仍未定位 SpatialUpmix 自然度因素，不能把旋鈕數字／HRTF accuracy 直接等同自然度改善。 | 提供「設計意圖／推估」語句，實測 HRTF fallback、附加 latency/limiter state、HFP/codec 推定必須誠實及時；集中 Strings 與 Motion token，保留可參數化的動畫時間（例如 marquee 距離）。加入文案治理 lint 避免把 glyph／測試字串誤判。與 DSP／testing 的 R3 gate 維持一致，不改 100% mapping。 |
| E13 P2 | QML offscreen gate 與 GPU/backends、shader 資源 provenance 覆蓋不全。 `__main__.py:166–183` 僅 processEvents 一次；`tools/check_qml_interactions.py`:20–41,62–75 獨立 IconButton；`tools/build_shaders.py`:23–31,48–59。 | VERIFIED：兩個既有 shader 使用鎖定 6.11.1 的 qsb 重新編譯，與 repo 二進位皆 byte-identical；poststack QSB 9 有 SPIR-V 100、GLSL 100es/120/150、HLSL 50、MSL 12。治理代理確認現 CI 已跑 frozen QML 及鍵盤 smoke，缺 qsb parity 持續 gate。Qt software backend 不支援 ShaderEffect；offscreen 不可代表 D3D11/Metal。 | CI 在固定 qsb 版本編譯至 temp，對照 hash/目標 reflection；明確在 real Window 連續跑事件循環並進入各 panel、切換模式與 fake model 注入，任何 QML warning 失敗。原生 D3D11/Metal software fallback screenshot、renderer log 與 packaged cold start 人工 gate；若 software fallback 蓋住封面內容，改成「裝飾失效不影響內容」不變量。Qt [ShaderEffect](https://doc.qt.io/qt-6/qml-qtquick-shadereffect.html)、[qsb manual](https://doc.qt.io/qt-6/qtshadertools-qsb.html)。 |

## 3. 已執行的最小重現

在 repo root（Linux；Windows/macOS 需自己的等價環境）：

```bash
APPDATA="$(mktemp -d)" QT_QPA_PLATFORM=offscreen .venv/bin/python - <<'PY'
from PySide6.QtCore import Qt, QMetaObject
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickItem
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from aurora.__main__ import _configure_engine, _restore_window_geometry
from aurora.core.config import Config, WindowGeometry
from aurora.bridge.player import PlayerController
from aurora.bridge.motion import MotionController

QQuickStyle.setStyle("Basic")
app = QGuiApplication([])
config = Config(mini_mode=True, open_panel="", reduce_motion=True,
                window=WindowGeometry(x=20,y=20,width=1000,height=700))
engine = QQmlApplicationEngine()
player = PlayerController(config, engine)
motion = MotionController(config, engine)
warnings = []
engine.warnings.connect(warnings.extend)
_configure_engine(engine, player, motion)
win = engine.rootObjects()[0]
print("mini before:", win.width(), win.height())
_restore_window_geometry(config, engine)
print("mini after:", win.width(), win.height(), win.x())
QMetaObject.invokeMethod(win, "toggleMiniMode")
win.requestActivate()
QTest.qWait(1300)

target = next(i for i in win.findChildren(QQuickItem)
              if i.metaObject().className().startswith("IconButton")
              and i.property("icon") == "folder" and i.isVisible())
target.forceActiveFocus()
app.processEvents()
print("Focus", target.hasActiveFocus(), "panel", win.property("openPanel"))
QTest.keyClick(win, Qt.Key.Key_Space)
app.processEvents()
print("Space", win.property("openPanel"))
QTest.keyClick(win, Qt.Key.Key_Return)
app.processEvents()
print("Enter", win.property("openPanel"))
toast = next(i for i in win.findChildren(QQuickItem)
             if i.metaObject().className().startswith("Toast"))
player.toast.emit("ONE")
print("one", toast.property("_current"))
player.toast.emit("TWO")
print("two", toast.property("_current"))
QTest.qWait(150)
print("later", toast.property("_current"), "warnings", len(warnings))
print("reduce motion", motion.reduceMotion, "grain", motion.grainEnabled)
win.close()
PY
```

實際原本為分開的幾個程序（避免 user state 交互，不在這份報告宣稱合併版已另跑一次）。重要觀測：mini before 540×180 → after 880×700 x=-80；Space 不切換、Enter 切換；Toast ONE→TWO 立刻覆寫；closed effects 75ms 仍 visible enabled，opacity 約 .66；動效開啟時關閉 panel x 仍 0（預期 27.5392）；0 runtime warnings。上述不屬實機渲染品質驗收。

Shader 驗證（未改工作樹）：

```bash
temp=$(mktemp -d)
for f in src/aurora/qml/Aurora/shaders/*.frag; do
  .venv/bin/pyside6-qsb --glsl 100es,120,150 --hlsl 50 --msl 12 \
    -o "$temp/$(basename "$f").qsb" "$f"
  cmp "$f.qsb" "$temp/$(basename "$f").qsb" || exit 1
done
.venv/bin/pyside6-qsb --dump src/aurora/qml/Aurora/shaders/poststack.frag.qsb
```

實際 SHA256：

- chromatic.frag.qsb：`f2742d68f929289fe462e43a7d1601d405cb2a1adbe046c6589ddf6be9a3c378`
- poststack.frag.qsb：`0549e98b493984c88d96d7e7d9db39018e97dc750cdf7cf1f77ae64bc72b5d0b`

## 4. 團隊 10 輪審查紀錄（各輪的具體研究及實際交流）

這是 E 代理的十輪實質工作紀錄；其中有獨立檢視、外部研究、重現以及跨代理交換，不冒充六位各自十次同步會議。

1. **契約梳理**：讀 root/QML AGENTS、Main、元件結構、QML gate。核對架構、性能與治理責任。確立「load ≠ interaction ≠ native screenshot」。開始與架構代理交換 mini/config 的 ownership，測試代理確認現 smoke 範圍。
2. **視窗生命週期**：重現 mini 啟動→Python restore→退出，架構代理回覆確認負座標 is_placed 及 panel state ownership。修復不可以只改數字，應區分 normal/mini，將常態面板持久化。
3. **鍵盤優先序**：Qt 官方 Keys/Shortcut 規格；在完整 Main 運行 QtTest 實測 Space/Return 行為；將反例回傳主代理與測試代理，後者確認原 synthetic harness 無 Main shortcut 覆蓋。
4. **非鼠標交互與焦點**：逐項盤點 transport、seek、volume、EQ、library/playlist/lyrics 等 control 可達性；與架構代理取得 paused seek 歌詞不更新、無 index 跳過第一曲等跨層證據，建議 QML 操作驗收須涵蓋 controller 狀態與音訊替身，不僅圖示點擊。
5. **Reduce Motion**：比對 Motion.qml token 和所有動畫，實測 grain/particle 狀態；查 W3C 參考及 Qt item 行為。反駁「縮短動畫就等於 reduce」的假設，提供三態 UI、OS 偏好更新與 transform 測試。
6. **面板時序與 Toast**：完整 Main 的 effects→playlist fade 測試，驗證舊面板仍 enabled、anchor/x 衝突；同一 Qt signal burst 使第一筆 toast 丟失。結果已向主代理回傳，建議 input/visual 層分離與獨立佇列狀態。
7. **效能與 frame timing**：效能代理回覆 Python tick 含 analyzer FFT、Spectrum apply 與 frameAdvanced，沒有 UI 可見性節流；我回覆 QML frameSwapped/actual frame rate 接線缺失與 preset dead flags。查 Qt 官方 QQuickWindow、SceneGraph、UniformAnimator、MultiEffect；共同結論是不要把固定 UI tick 當真實 FPS 或以 Rust 盲目遷移。
8. **文字與裝置狀態**：Qt 官方 Text.AutoText 注意事項 + harness 測得 literal markup 寬度差；治理代理回覆 Windows 11 unified endpoint、HFP/codec 不能僅以名稱/PCM率斷言。比對 SettingsPanel 對 macOS file association 的錯文案；要求未知/推定/量測信心語意一致。
9. **Shader 與發行現實**：向治理代理詢問 QSB 漂移與原生渲染覆蓋；其回覆 #58 CI 的 frozen QML、keyboard smoke 已跑過，但沒有 QSB parity/native render。重新編譯兩 shader 得到 byte-identical，回傳治理代理；保持「本次 QSB PASS／未來 CI 缺 gate／驗收仍需要實機」三者分開。
10. **收斂及驗收排序**：按可重現風險排序 E01–E13、分證據級，合併架構代理的通知／歌詞狀態、測試代理的 production Main harness 及治理代理的 packaging 覆蓋。將 UI 修復階段拆為 P1 正確性與無障礙、P2 視覺效能與文件；沒有修改 DSP 參數或擅自判定音質。

## 5. 建議實作順序、產品驗收界線

- **階段 E-FIX-1（本機即可）**：先 E01、E02、E05、E06、E08，均有反例；以 production harness 固定 QtTest/event-loop 重現。架構代理另有 paused seek／清單狀態等 controller 回歸，應排在 UI 交付前，避免修 UI 卻掩蓋資料 bug。
- **E-FIX-2**：E03、E04、E09 無障礙與平台能力，E07 穩定 frame clock；維持 Basic、現有功能、QML context ownership，新增 focused state/actual frame gate。
- **E-FIX-3**：E10–E13，現有 shader byte-identical 為正面基線；做可停裝飾、適性設計、font scale、visual regression、原生 renderer/frozen gate。效能 acceptance 建議同機同版本 A/B：兩種 OS、normal/mini、paused/playing、開關 panel 及 1080p/4K；記 frame interval p50/p95/p99、CPU/GPU、音訊 callback overruns、記憶體，先 baseline 後設定門檻，不拿 shared VM 數字冒充權威。
- 原生驗收矩陣：Windows 11 D3D11（含 100/125/150/200% DPI、多螢幕），macOS arm64 Metal（Retina、多螢幕、系統 Reduce Motion/VoiceOver）；若 software backend 不支援 shader 應降級仍能看/操作。測圖皆使用合成素材、長 Unicode 標題/無封面/亮暗封面/損壞封面、繁中與長標籤；不需公開私人音樂。
- 現環境未提供 Windows/macOS 原生渲染及音訊設備。因此人工／原生驗收仍是 **MANUAL-VERIFICATION-REQUIRED**；這份報告僅證明目前可重現的程式問題與 QSB 一致性，不宣布 UI「達到完美」或已修復。
