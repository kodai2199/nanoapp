pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// The top bar: an optional back button, the path as crumbs, the title and a slot for buttons. When the
// bar is narrow the crumbs shrink first, the title keeps a minimum and the buttons stay inside.
Rectangle {
    id: root

    property string title
    // A list of strings, drawn before the title with a chevron after each.
    property var path: []
    // The accessible name of the back button; the button shows when this is not empty.
    property string backLabel
    default property alias trailing: trailingSlot.data
    signal back

    implicitHeight: Theme.rowHeight + Theme.borderWidth
    implicitWidth: bar.implicitWidth + Theme.space4 * 2
    color: Theme.surfaceRaised
    Accessible.role: Accessible.Pane
    Accessible.name: title

    data: [
        RowLayout {
            id: bar

            anchors.fill: parent
            anchors.bottomMargin: Theme.borderWidth
            anchors.leftMargin: Theme.space3
            anchors.rightMargin: Theme.space3
            spacing: Theme.space2

            AppIconButton {
                visible: root.backLabel !== ""
                label: root.backLabel
                iconName: "arrow-left"
                onClicked: root.back()
            }
            RowLayout {
                id: crumbs

                visible: root.path.length > 0
                spacing: Theme.space2
                Layout.fillWidth: true
                Layout.maximumWidth: Math.min(implicitWidth, root.width * 0.4)
                Layout.minimumWidth: 0

                Repeater {
                    model: root.path

                    RowLayout {
                        id: crumb

                        required property string modelData
                        required property int index

                        spacing: Theme.space2
                        Layout.fillWidth: true
                        Layout.maximumWidth: implicitWidth
                        Layout.alignment: Qt.AlignVCenter
                        // The last crumb is the one that stays, so it keeps the most; the earlier ones
                        // give way first but always show a few letters.
                        Layout.minimumWidth: Math.min(crumbLabel.implicitWidth,
                                                      crumb.index === root.path.length - 1
                                                      ? Theme.space7 * 2 : Theme.space7)
                            + Theme.iconSmall + Theme.space2

                        AppLabel {
                            id: crumbLabel

                            text: crumb.modelData
                            role: "muted"
                            Layout.fillWidth: true
                            Layout.maximumWidth: implicitWidth
                            Layout.minimumWidth: 0
                        }
                        Icon {
                            name: "chevron-right"
                            size: Theme.iconSmall
                            color: Theme.textMuted
                        }
                    }
                }
            }
            AppLabel {
                text: root.title
                role: "title"
                Layout.fillWidth: true
                Layout.minimumWidth: Theme.space7 * 2
                Layout.alignment: Qt.AlignVCenter
            }
            RowLayout {
                id: trailingSlot

                spacing: Theme.space2
                Layout.fillWidth: true
                Layout.maximumWidth: Math.min(implicitWidth, root.width * 0.5)
                Layout.minimumWidth: 0
                Layout.alignment: Qt.AlignVCenter
            }
        },
        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: Theme.borderWidth
            color: Theme.divider
        }
    ]
}
