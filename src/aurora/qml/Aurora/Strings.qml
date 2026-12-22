pragma Singleton
import QtQuick

/*! 所有 UI 文案集中在這裡。日後要做多語系只需要換這一個檔案。 */
QtObject {
    readonly property string appName: "Novahusk"
    readonly property string appSubtitle: "星骸"
    readonly property string chooseMusicFolder: "選擇音樂資料夾"
    readonly property string motionPreference: "動態效果"
    readonly property string followSystemMotion: "跟隨系統"
    readonly property string reduceMotion: "減少動畫"
    readonly property string fullMotion: "完整動畫"
    readonly property string increaseFont: "放大字體"
    readonly property string decreaseFont: "縮小字體"
    readonly property string fontPreset: "字體大小"
    readonly property string addFolder: "新增音樂資料夾"
    readonly property string clearSearch: "清除搜尋"

    // 傳輸控制
    readonly property string play: "播放"
    readonly property string pause: "暫停"
    readonly property string previous: "上一首"
    readonly property string next: "下一首"
    readonly property string shuffle: "隨機播放"
    readonly property string repeat: "循環模式"
    readonly property string mute: "靜音"
    readonly property string volume: "音量"
    readonly property string playbackPosition: "播放進度"

    // 面板
    readonly property string playlist: "播放清單"
    readonly property string lyrics: "歌詞"
    readonly property string quality: "音質"
    readonly property string library: "音樂庫"
    readonly property string settings: "設定"
    readonly property string effects: "音效"

    // 音效
    readonly property string equalizer: "等化器"
    readonly property string equalizerHint: "拉高某一段時，整條曲線會自動降低相同的量，所以音量不會變大、也不會破音。"
    readonly property string spatial: "空間音效（實驗性）"
    readonly property string spatialHint: "把左右不相關的殘響與環境音展開，置中的人聲與低音維持原位。目前的聽測顯示它可能讓聲音變得不自然，不喜歡就關掉。"
    readonly property string binaural: "耳機空間化（實驗性）"
    readonly property string binauralHint: "模擬聲音繞過頭部到達兩耳的時間差與音量差，目標是讓聲音不要全擠在頭裡；效果因人而異。給耳機用；喇叭不需要。"
    readonly property string binauralSynthetic: "目前用內建的球形頭模型：有左右與遠近感，但沒有耳廓，前後分不太出來。"
    readonly property string binauralMeasured: "目前用你匯入的實測 HRTF 資料。"
    readonly property string binauralFallback: "選定的實測資料未能完整載入；至少一級使用內建合成模型。"
    readonly property string hrtfProfile: "HRTF 設定檔"
    readonly property string hrtfProfileSynthetic: "內建合成模型"
    readonly property string hrtfAccuracy: "空間精準度"
    readonly property string hrtfAccuracyHint: "高：方向感更精準。低：音色更自然。時間差與音量差不受影響，調整的只有耳廓造成的細微頻率起伏。"
    readonly property string hrtfProfileHint: "每一組是一個人（或一顆假人頭）的耳朵量測。別人的耳朵不一定適合你，用聽的挑最自然的那一組。"
    readonly property string resetEq: "歸零"
    readonly property string headroom: "自動餘裕"
    readonly property string addedLatency: "額外延遲"
    readonly property string effectsOff: "關閉時完全不處理訊號，也不會有延遲。"
    readonly property string limiterEngaged: "限幅器曾經作動 —— 已降低峰值，保護 −1 dBTP 輸出上限"
    readonly property string fxDegraded: "音效發生錯誤，已自動停用"

    // 空狀態
    readonly property string emptyPlaylist: "把音樂檔或資料夾拖進來"
    readonly property string emptyPlaylistHint: "支援 MP3 · FLAC · WAV · OGG"
    readonly property string noLyrics: "這首歌沒有歌詞"
    readonly property string noLyricsHint: "把同名的 .lrc 放在音樂檔旁邊就會自動載入"
    readonly property string losslessContainer: "無損容器"
    readonly property string noTrack: "沒有播放中的曲目"

    // 音質面板
    readonly property string signalChain: "輸出鏈路"
    readonly property string codecReasons: "推理依據"
    readonly property string measuring: "量測中"
    readonly property string unrated: "未評級"
    readonly property string unratedReason: "資訊不足，暫不評級"
    readonly property string handsFreeWarning: "目前是藍牙通話模式，音質受限"

    // 視窗
    readonly property string minimise: "最小化"
    readonly property string miniMode: "迷你模式"
    readonly property string fullscreenMode: "全螢幕"
    readonly property string close: "關閉"
    readonly property string cinemaMode: "電影模式"
    readonly property string qualityPreset: "畫質"

    // 檔案關聯
    readonly property string openWithTitle: "用 " + appName + " 開啟音樂檔"
    readonly property string openWithRegistered: "已註冊。在檔案上按右鍵 →「開啟方式」就能選 " + appName + "。"
    readonly property string openWithUnregistered: "註冊後，MP3、FLAC、WAV、OGG 都能用 " + appName + " 開啟。這只是加入選項，不會動到你現有的關聯。"

    // 拖放
    readonly property string dropHere: "放開以加入播放清單"
}
