import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme

// The side bar's shell: brand row, a body that scrolls, a foot pinned to the bottom.
Rectangle {
    id: root

    property string name

    // The side bar is narrow (the steps show only their icons): the brand keeps only its mark.
    property bool folded: false
    default property alias body: bodyColumn.data
    property alias foot: footColumn.data

    // Bring `item`, when it is a row of the body, inside the visible part; the foot stays where it is.
    function reveal(item: Item): void {
        let inBody = false
        for (let parent = item; parent && !inBody; parent = parent.parent)
            inBody = parent === bodyColumn
        if (!inBody)
            return
        const margin = Theme.selectionRingWidth
        const top = item.mapToItem(flick.contentItem, 0, 0).y - margin
        const bottom = top + item.height + margin * 2
        const maxY = Math.max(0, flick.contentHeight - flick.height)
        if (top < flick.contentY)
            flick.contentY = Math.max(0, top)
        else if (bottom > flick.contentY + flick.height)
            flick.contentY = Math.min(maxY, bottom - flick.height)
    }

    Connections {
        target: root.Window.window
        function onActiveFocusItemChanged() {
            root.reveal(root.Window.window.activeFocusItem)
        }
    }

    implicitWidth: Theme.sidebarWidth
    color: Theme.surfaceSide
    Accessible.role: Accessible.Pane
    Accessible.name: name

    // The brand row's top: with our own title bar, a margin under the top edge; under the system's (macOS), right
    // under that bar, so the row starts at the same left edge as the rest of the side bar instead of beside the
    // traffic lights.
    readonly property int brandTop: Theme.ownFrame || Theme.titleInsetTop <= 0 ? Theme.space4 : Theme.titleInsetTop

    Rectangle {
        anchors.right: parent.right
        width: Theme.borderWidth
        height: parent.height
        color: Theme.divider
    }

    // The brand row is an empty stretch of the title bar (under the controls).
    AppDragArea {
        width: parent.width
        height: Theme.space4 + Theme.space6
    }
    ColumnLayout {
        anchors.fill: parent
        anchors.topMargin: root.brandTop
        anchors.bottomMargin: Theme.space3
        anchors.leftMargin: Theme.space3
        anchors.rightMargin: Theme.space3 + Theme.borderWidth
        spacing: 0

        RowLayout {
            objectName: "brandRow"

            spacing: Theme.space3 - Theme.borderWidth * 2
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.space6
            Layout.leftMargin: Theme.space2
            Layout.bottomMargin: Theme.space5 - Theme.space1

            AppMark {
                objectName: "brandMark"

                Layout.alignment: Qt.AlignVCenter
            }
            // The wordmark, as the logo spells it: "nano" strong, "app" light and muted, in Space Grotesk.
            Row {
                objectName: "brandWord"
                visible: !root.folded
                spacing: 0
                Layout.fillWidth: true
                Layout.alignment: Qt.AlignVCenter
                Accessible.ignored: true

                Repeater {
                    model: [LogoSpec.wordStrong, LogoSpec.wordLight]

                    AppLabel {
                        required property string modelData
                        required property int index
                        readonly property int weight: index === 0 ? LogoSpec.wordStrongWeight : LogoSpec.wordLightWeight
                        text: modelData
                        role: "name"
                        color: index === 0 ? Theme.text : Theme.textMuted
                        font.family: LogoSpec.fontFamily
                        font.pixelSize: Theme.brandWordSize
                        font.weight: weight
                        font.variableAxes: ({ "wght": weight }) // lint-ok: a font axis tag, not text
                    }
                }
            }
        }

        Flickable {
            id: flick
            objectName: "sidebarScroll"

            clip: true
            contentWidth: width
            contentHeight: bodyColumn.implicitHeight
            boundsBehavior: Flickable.StopAtBounds
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0
            Layout.leftMargin: -Theme.selectionRingWidth
            Layout.rightMargin: -Theme.selectionRingWidth
            ScrollBar.vertical: AppScrollBar {}

            ColumnLayout {
                id: bodyColumn

                x: Theme.selectionRingWidth
                width: flick.width - Theme.selectionRingWidth * 2
                spacing: Theme.space1
            }
        }

        Rectangle {
            visible: footColumn.children.length > 0
            color: Theme.divider
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.borderWidth
            Layout.bottomMargin: Theme.space3
        }
        ColumnLayout {
            id: footColumn

            spacing: Theme.space2
            Layout.fillWidth: true
        }
    }
}
