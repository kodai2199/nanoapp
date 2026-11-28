import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// The card naming the session: whose it is (badge, small user name) and in which group (bold).
Rectangle {
    id: root

    property string caption
    property string initials
    property string userName
    property string groupName

    implicitWidth: Theme.sidebarWidth
    implicitHeight: column.implicitHeight + Theme.space3 * 2
    radius: Theme.radiusLarge
    color: Theme.surfaceCard
    border.width: Theme.borderWidth
    border.color: Theme.divider
    Accessible.role: Accessible.Grouping
    Accessible.name: groupName
    Accessible.description: userName

    ColumnLayout {
        id: column

        anchors.fill: parent
        anchors.margins: Theme.space3
        spacing: Theme.space2

        AppLabel {
            visible: root.caption !== ""
            text: root.caption
            role: "caps"
            Layout.fillWidth: true
        }
        RowLayout {
            spacing: Theme.space3
            Layout.fillWidth: true

            AppAvatar {
                initials: root.initials
                tone: "accent"
                Layout.alignment: Qt.AlignVCenter
            }
            ColumnLayout {
                spacing: 0
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                Layout.alignment: Qt.AlignVCenter

                AppLabel {
                    text: root.userName
                    role: "name"
                    elide: Text.ElideRight
                    Layout.fillWidth: true
                }
                AppLabel {
                    text: root.groupName
                    role: "detail"
                    wrap: true
                    maximumLineCount: 2
                    elide: Text.ElideRight
                    Layout.fillWidth: true
                }
            }
        }
    }
}
