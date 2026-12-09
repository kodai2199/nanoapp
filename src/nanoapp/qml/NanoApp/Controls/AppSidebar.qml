import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme

// The side bar's shell: brand row, a body that scrolls, a foot pinned to the bottom.
Rectangle {
    id: root

    property string name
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

    // The brand row's top: with our own title bar, a margin under the top edge; under the system's, the row is
    // level with the traffic lights (centred in the bar). The body does not move: the row's bottom margin takes up
    // the difference. Without a system bar to match (no inset: our own frame, or a bare control) it is the usual margin.
    readonly property int brandTop: Theme.ownFrame || Theme.titleInsetTop <= 0
        ? Theme.space4 : Math.round(Theme.titleInsetTop / 2 - Theme.space6 / 2)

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
            Layout.leftMargin: Theme.space2 + Theme.titleInsetLeft
            Layout.bottomMargin: Theme.space5 - Theme.space1 + Theme.space4 - root.brandTop

            AppMark {
                objectName: "brandMark"

                Layout.alignment: Qt.AlignVCenter
            }
            AppLabel {
                text: root.name
                role: "name"
                Layout.fillWidth: true
                Layout.alignment: Qt.AlignVCenter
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
