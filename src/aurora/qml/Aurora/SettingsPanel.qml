import QtQuick
import QtQuick.Controls

Item {
    id: root

    property var controller: null
    property var motionController: null
    property color accent: "#7B2FF7"
    property bool open: false

    function applyFontScale(requestedScale) {
        const bounded = Math.max(0.8, Math.min(1.35, requestedScale));
        const normalized = Math.round(bounded * 20) / 20;
        fontSlider.value = normalized;
        Appearance.fontScale = normalized;
        if (root.controller && Math.abs(root.controller.fontScale - normalized) > 0.001) {
            root.controller.setFontScale(normalized);
        }
    }

    Component.onCompleted: {
        const initialScale = root.controller ? root.controller.fontScale : Appearance.fontScale;
        root.applyFontScale(initialScale);
    }

    Connections {
        target: root.controller
        function onFontScaleChanged() {
            const savedScale = root.controller.fontScale;
            fontSlider.value = savedScale;
            Appearance.fontScale = savedScale;
        }
    }

    enabled: open
    visible: open || opacity > 0.01
    opacity: open ? 1.0 : 0.0
    property real slide: open ? 0 : parent.width * 0.08 * Motion.travel
    transform: Translate { x: root.slide }

    Behavior on opacity { NumberAnimation { duration: Motion.panel } }
    Behavior on slide {
        NumberAnimation {
            duration: Motion.reduced ? 0 : Motion.panel
            easing.type: Easing.BezierSpline
            easing.bezierCurve: Motion.emphasizedDecelerate
        }
    }

    GlassPanel {
        anchors.fill: parent
        tint: root.accent

        Text { textFormat: Text.PlainText
            id: header
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.margins: 18
            text: Strings.settings
            color: "white"
            font.pixelSize: 13 * Appearance.fontScale
            font.letterSpacing: 2.2
            font.weight: Font.DemiBold
        }

        Flickable {
            id: settingsScroll
            anchors.top: header.bottom
            anchors.topMargin: 24
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 16
            anchors.margins: 20
            contentWidth: width
            contentHeight: settingsContent.implicitHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds

            Column {
                id: settingsContent
                width: settingsScroll.width
                spacing: 10

            Item {
                width: parent.width
                height: Math.max(scaleTitle.implicitHeight, currentLabel.implicitHeight)

                Text { textFormat: Text.PlainText
                    id: scaleTitle
                    anchors.left: parent.left
                    anchors.verticalCenter: parent.verticalCenter
                    text: "介面字體大小"
                    color: "white"
                    font.pixelSize: 15 * Appearance.fontScale
                    font.weight: Font.DemiBold
                }
                Text { textFormat: Text.PlainText
                    id: currentLabel
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    text: Math.round(fontSlider.value * 100) + "%"
                    color: root.accent
                    font.pixelSize: 13 * Appearance.fontScale
                    font.family: "Consolas"
                    font.weight: Font.DemiBold
                }
            }
            Text { textFormat: Text.PlainText
                width: parent.width
                text: "調整後立即套用到播放器的文字，設定會在下次開啟時保留。"
                color: Qt.rgba(1, 1, 1, 0.46)
                font.pixelSize: 11 * Appearance.fontScale
                wrapMode: Text.WordWrap
            }

            Item {
                width: parent.width
                height: 40

                Rectangle {
                    id: decreaseButton
                    activeFocusOnTab: root.open
                    property bool consumesPlayerShortcuts: true
                    Accessible.role: Accessible.Button
                    Accessible.name: Strings.decreaseFont
                    Accessible.onPressAction: root.applyFontScale(
                        fontSlider.value - 0.05)
                    Keys.onShortcutOverride: (event) => {
                        if (event.key === Qt.Key_Return || event.key === Qt.Key_Space)
                            event.accepted = true
                    }
                    Keys.onPressed: (event) => {
                        if (event.key === Qt.Key_Return || event.key === Qt.Key_Space) {
                            if (!event.isAutoRepeat)
                                root.applyFontScale(fontSlider.value - 0.05)
                            event.accepted = true
                        }
                    }
                    anchors.left: parent.left
                    anchors.verticalCenter: parent.verticalCenter
                    width: 34
                    height: 34
                    radius: 17
                    color: decreaseHover.hovered
                           ? Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0.22)
                           : Qt.rgba(1, 1, 1, 0.08)
                    border.width: activeFocus ? 2 : 1
                    border.color: Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0.55)

                    Rectangle {
                        anchors.centerIn: parent
                        width: 12
                        height: 2
                        radius: 1
                        color: "white"
                    }
                    HoverHandler { id: decreaseHover; cursorShape: Qt.PointingHandCursor }
                    TapHandler { onTapped: root.applyFontScale(fontSlider.value - 0.05) }
                }

                Slider {
                    property bool consumesPlayerShortcuts: true
                    id: fontSlider
                    anchors.left: decreaseButton.right
                    anchors.leftMargin: 12
                    anchors.right: increaseButton.left
                    anchors.rightMargin: 12
                    anchors.verticalCenter: parent.verticalCenter
                    from: 0.8
                    to: 1.35
                    stepSize: 0.05
                    snapMode: Slider.SnapAlways
                    live: true
                    value: 1.0
                    onMoved: root.applyFontScale(value)
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    background: Rectangle {
                        x: fontSlider.leftPadding
                        y: fontSlider.topPadding + fontSlider.availableHeight / 2 - height / 2
                        width: fontSlider.availableWidth
                        height: 4
                        radius: 2
                        color: Qt.rgba(1, 1, 1, 0.14)
                        Rectangle {
                            width: fontSlider.visualPosition * parent.width
                            height: parent.height
                            radius: 2
                            color: root.accent
                        }
                    }
                    handle: Rectangle {
                        x: fontSlider.leftPadding + fontSlider.visualPosition * (fontSlider.availableWidth - width)
                        y: fontSlider.topPadding + fontSlider.availableHeight / 2 - height / 2
                        width: 16
                        height: 16
                        radius: 8
                        color: "white"
                        border.width: 3
                        border.color: root.accent
                    }
                }

                Rectangle {
                    id: increaseButton
                    activeFocusOnTab: root.open
                    property bool consumesPlayerShortcuts: true
                    Accessible.role: Accessible.Button
                    Accessible.name: Strings.increaseFont
                    Accessible.onPressAction: root.applyFontScale(
                        fontSlider.value + 0.05)
                    Keys.onShortcutOverride: (event) => {
                        if (event.key === Qt.Key_Return || event.key === Qt.Key_Space)
                            event.accepted = true
                    }
                    Keys.onPressed: (event) => {
                        if (event.key === Qt.Key_Return || event.key === Qt.Key_Space) {
                            if (!event.isAutoRepeat)
                                root.applyFontScale(fontSlider.value + 0.05)
                            event.accepted = true
                        }
                    }
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    width: 34
                    height: 34
                    radius: 17
                    color: increaseHover.hovered
                           ? Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0.22)
                           : Qt.rgba(1, 1, 1, 0.08)
                    border.width: activeFocus ? 2 : 1
                    border.color: Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0.55)

                    Item {
                        anchors.centerIn: parent
                        width: 12
                        height: 12
                        Rectangle {
                            anchors.centerIn: parent
                            width: parent.width
                            height: 2
                            radius: 1
                            color: "white"
                        }
                        Rectangle {
                            anchors.centerIn: parent
                            width: 2
                            height: parent.height
                            radius: 1
                            color: "white"
                        }
                    }
                    HoverHandler { id: increaseHover; cursorShape: Qt.PointingHandCursor }
                    TapHandler { onTapped: root.applyFontScale(fontSlider.value + 0.05) }
                }
            }

            Row {
                width: parent.width
                spacing: 8

                Repeater {
                    model: [0.8, 1.0, 1.2, 1.35]

                    Rectangle {
                        required property real modelData
                        activeFocusOnTab: root.open
                        property bool consumesPlayerShortcuts: true
                        Accessible.role: Accessible.Button
                        Accessible.name: Strings.fontPreset + " " + Math.round(modelData * 100) + "%"
                        Accessible.onPressAction: root.applyFontScale(modelData)
                        Keys.onShortcutOverride: (event) => {
                            if (event.key === Qt.Key_Space || event.key === Qt.Key_Return)
                                event.accepted = true
                        }
                        Keys.onPressed: (event) => {
                            if (event.key === Qt.Key_Space || event.key === Qt.Key_Return) {
                                if (!event.isAutoRepeat) root.applyFontScale(modelData)
                                event.accepted = true
                            }
                        }
                        width: (parent.width - parent.spacing * 3) / 4
                        height: 32
                        radius: 8
                        readonly property bool selected:
                            Math.abs(fontSlider.value - modelData) < 0.001
                        color: selected
                               ? Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0.28)
                               : Qt.rgba(1, 1, 1, presetHover.hovered ? 0.11 : 0.055)
                        border.width: activeFocus ? 2 : 1
                        border.color: selected
                                      ? root.accent
                                      : Qt.rgba(1, 1, 1, 0.12)

                        Text { textFormat: Text.PlainText
                            anchors.centerIn: parent
                            text: Math.round(parent.modelData * 100) + "%"
                            color: parent.selected ? "white" : Qt.rgba(1, 1, 1, 0.62)
                            font.pixelSize: 10 * Appearance.fontScale
                            font.family: "Consolas"
                            font.weight: parent.selected ? Font.DemiBold : Font.Normal
                        }
                        HoverHandler { id: presetHover; cursorShape: Qt.PointingHandCursor }
                        TapHandler { onTapped: root.applyFontScale(parent.modelData) }
                    }
                }
            }

            Rectangle {
                width: parent.width
                height: 1
                color: Qt.rgba(1, 1, 1, 0.10)
            }
            Text { textFormat: Text.PlainText
                width: parent.width
                text: Strings.motionPreference
                color: "white"
                font.pixelSize: 15 * Appearance.fontScale
            }
            ComboBox {
                id: motionChoice
                width: parent.width
                model: [Strings.followSystemMotion, Strings.reduceMotion,
                        Strings.fullMotion]
                currentIndex: root.motionController ? root.motionController.motionPreference : 0
                onActivated: {
                    if (!root.motionController)
                        return
                    if (index === 0)
                        root.motionController.followSystemMotion()
                    else
                        root.motionController.setReduceMotion(index === 1)
                }
                Accessible.name: Strings.motionPreference
            }

            // ---------------------------------------------------- 檔案關聯
            Column {
                width: parent.width
                spacing: 10
                visible: root.controller ? root.controller.fileTypesSupported : false

            Rectangle {
                width: parent.width
                height: 1
                color: Qt.rgba(1, 1, 1, 0.10)
            }

            Text { textFormat: Text.PlainText
                width: parent.width
                text: "用 AURORA 開啟音樂檔"
                color: "white"
                font.pixelSize: 15 * Appearance.fontScale
                font.weight: Font.DemiBold
            }

            Text { textFormat: Text.PlainText
                width: parent.width
                text: player.fileTypesRegistered
                      ? "已註冊。在檔案上按右鍵 →「開啟方式」就能選 AURORA。"
                      : "註冊後，MP3、FLAC、WAV、OGG 都能用 AURORA 開啟。"
                        + "這只是加入選項，不會動到你現有的關聯。"
                color: Qt.rgba(1, 1, 1, 0.46)
                font.pixelSize: 11 * Appearance.fontScale
                wrapMode: Text.WordWrap
            }

            Row {
                width: parent.width
                spacing: 8

                Rectangle {
                    width: (parent.width - parent.spacing) / 2
                    height: 34
                    radius: 8
                    color: player.fileTypesRegistered
                           ? Qt.rgba(1, 1, 1, registerHover.hovered ? 0.11 : 0.055)
                           : Qt.rgba(root.accent.r, root.accent.g, root.accent.b,
                                     registerHover.hovered ? 0.38 : 0.26)
                    border.width: 1
                    border.color: player.fileTypesRegistered
                                  ? Qt.rgba(1, 1, 1, 0.12)
                                  : root.accent
                    Behavior on color { ColorAnimation { duration: Motion.hover } }

                    Text { textFormat: Text.PlainText
                        anchors.centerIn: parent
                        text: player.fileTypesRegistered ? "移除關聯" : "註冊檔案關聯"
                        color: "white"
                        font.pixelSize: 12 * Appearance.fontScale
                        font.weight: Font.DemiBold
                    }
                    HoverHandler { id: registerHover; cursorShape: Qt.PointingHandCursor }
                    TapHandler {
                        onTapped: player.fileTypesRegistered
                                  ? player.unregisterFileTypes()
                                  : player.registerFileTypes()
                    }
                }

                Rectangle {
                    width: (parent.width - parent.spacing) / 2
                    height: 34
                    radius: 8
                    color: Qt.rgba(1, 1, 1, defaultHover.hovered ? 0.11 : 0.055)
                    border.width: 1
                    border.color: Qt.rgba(1, 1, 1, 0.12)
                    Behavior on color { ColorAnimation { duration: Motion.hover } }

                    Text { textFormat: Text.PlainText
                        anchors.centerIn: parent
                        text: "設為預設…"
                        color: Qt.rgba(1, 1, 1, 0.85)
                        font.pixelSize: 12 * Appearance.fontScale
                    }
                    HoverHandler { id: defaultHover; cursorShape: Qt.PointingHandCursor }
                    TapHandler { onTapped: player.openDefaultAppsSettings() }
                }
            }

            Text { textFormat: Text.PlainText
                width: parent.width
                text: "「設為預設」會開啟 Windows 的預設應用程式設定。"
                      + "Windows 10 之後只有你本人能指定預設播放器，程式自己設會被系統重設。"
                color: Qt.rgba(1, 1, 1, 0.32)
                font.pixelSize: 10 * Appearance.fontScale
                wrapMode: Text.WordWrap
            }
            }
            }
        }
    }
}
