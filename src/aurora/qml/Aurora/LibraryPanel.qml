import QtQuick

Item {
    id: root

    property var controller: null
    property color accent: "#7B2FF7"
    property bool open: false

    signal pickFolderRequested()
    signal activated(string folder)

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
            text: Strings.library
            color: "white"
            font.pixelSize: (13) * Appearance.fontScale
            font.letterSpacing: 2.2
            font.weight: Font.DemiBold
        }

        Text { textFormat: Text.PlainText
            anchors.right: parent.right
            anchors.rightMargin: 18
            anchors.verticalCenter: header.verticalCenter
            text: "+ 資料夾"
            Rectangle {
                anchors.fill: parent
                anchors.margins: -4
                radius: 4
                color: "transparent"
                border.color: root.accent
                border.width: 2
                visible: parent.activeFocus
            }
            activeFocusOnTab: root.open
            property bool consumesPlayerShortcuts: true
            Accessible.role: Accessible.Button
            Accessible.name: Strings.addFolder
            Accessible.onPressAction: root.pickFolderRequested()
            Keys.onShortcutOverride: (event) => {
                if (event.key === Qt.Key_Space || event.key === Qt.Key_Return)
                    event.accepted = true
            }
            Keys.onPressed: (event) => {
                if (event.key === Qt.Key_Space || event.key === Qt.Key_Return) {
                    if (!event.isAutoRepeat) root.pickFolderRequested()
                    event.accepted = true
                }
            }
            color: root.accent
            font.pixelSize: (11) * Appearance.fontScale
            font.weight: Font.DemiBold
            HoverHandler { cursorShape: Qt.PointingHandCursor }
            TapHandler { onTapped: root.pickFolderRequested() }
        }

        Column {
            anchors.centerIn: parent
            width: parent.width - 48
            spacing: 8
            visible: list.count === 0
            Text { textFormat: Text.PlainText
                anchors.horizontalCenter: parent.horizontalCenter
                text: "尚未加入音樂資料夾"
                color: Qt.rgba(1, 1, 1, 0.60)
                font.pixelSize: (16) * Appearance.fontScale
            }
            Text { textFormat: Text.PlainText
                anchors.horizontalCenter: parent.horizontalCenter
                width: parent.width
                text: "加入後，每個子資料夾都會成為一張歌單"
                color: Qt.rgba(1, 1, 1, 0.34)
                font.pixelSize: (11) * Appearance.fontScale
                wrapMode: Text.WordWrap
                horizontalAlignment: Text.AlignHCenter
            }
        }

        ListView {
            id: list
            anchors.top: header.bottom
            anchors.topMargin: 12
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.margins: 12
            anchors.bottomMargin: 16
            model: root.controller ? root.controller.libraryPlaylists : []
            clip: true
            spacing: 4

            delegate: Item {
                id: entry
                required property var modelData
                width: list.width
                height: 58
                activeFocusOnTab: root.open
                property bool consumesPlayerShortcuts: true
                Accessible.role: Accessible.ListItem
                Accessible.name: entry.modelData.label + "，" + entry.modelData.count + " 首"
                Accessible.onPressAction: root.activated(entry.modelData.path)
                Keys.onShortcutOverride: (event) => {
                    if (event.key === Qt.Key_Return || event.key === Qt.Key_Space)
                        event.accepted = true
                }
                Keys.onPressed: (event) => {
                    if (event.key === Qt.Key_Return || event.key === Qt.Key_Space) {
                        if (!event.isAutoRepeat)
                            root.activated(entry.modelData.path)
                        event.accepted = true
                    }
                }
                Rectangle {
                    anchors.fill: parent
                    radius: 8
                    color: Qt.rgba(1, 1, 1, hover.hovered ? 0.08 : 0.035)
                    Behavior on color { ColorAnimation { duration: Motion.hover } }
                }
                Column {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.margins: 12
                    spacing: 3
                    Text { textFormat: Text.PlainText
                        width: parent.width
                        text: entry.modelData.label
                        color: "white"
                        font.pixelSize: (13) * Appearance.fontScale
                        font.weight: Font.DemiBold
                        elide: Text.ElideRight
                    }
                    Text { textFormat: Text.PlainText
                        width: parent.width
                        text: entry.modelData.count + " 首 · " + entry.modelData.path
                        color: Qt.rgba(1, 1, 1, 0.42)
                        font.pixelSize: (10) * Appearance.fontScale
                        elide: Text.ElideMiddle
                    }
                }
                HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
                TapHandler { onTapped: root.activated(entry.modelData.path) }
            }
        }
    }
}
