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

    implicitWidth: Theme.sidebarWidth
    color: Theme.surfaceSide
    Accessible.role: Accessible.Pane
    Accessible.name: name

    Rectangle {
        anchors.right: parent.right
        width: Theme.borderWidth
        height: parent.height
        color: Theme.divider
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.topMargin: Theme.space4
        anchors.bottomMargin: Theme.space3
        anchors.leftMargin: Theme.space3
        anchors.rightMargin: Theme.space3 + Theme.borderWidth
        spacing: 0

        RowLayout {
            spacing: Theme.space3 - Theme.borderWidth * 2
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.space6
            Layout.leftMargin: Theme.space2
            Layout.bottomMargin: Theme.space5 - Theme.space1

            AppMark {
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
