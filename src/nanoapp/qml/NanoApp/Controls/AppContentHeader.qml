pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// The head of the content: an optional badge and crumbs, the title, a line under it, and room for the one
// main action (declare it inside).
Item {
    id: root

    property string initials
    property var crumbs: []
    property string title
    property string subtitle
    default property alias action: actionSlot.data
    // Under the title: a line that is more than text (a state with its dot).
    property alias detail: detailSlot.data
    // Beside the title: a tag with the state.
    property alias beside: besideSlot.data
    // The crumb that goes somewhere (-1: none): focusable, Enter and click send `crumbClicked`; `linkName` is
    // its objectName and `linkItem` the item itself.
    property int linkedCrumb: -1
    property string linkName
    property Item linkItem

    signal crumbClicked

    // the actions start below the top, and what they say may wrap: both count
    implicitHeight: Math.max(texts.implicitHeight, actionSlot.implicitHeight + actionSlot.Layout.topMargin)
    implicitWidth: Theme.windowMinWidth - Theme.sidebarWidth
    Accessible.role: Accessible.Heading
    Accessible.name: title
    Accessible.description: subtitle

    RowLayout {
        anchors.fill: parent
        spacing: Theme.space4

        ColumnLayout {
            id: texts

            spacing: 0
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.alignment: Qt.AlignVCenter

            RowLayout {
                visible: root.initials !== "" || root.crumbs.length > 0
                Layout.minimumHeight: Theme.avatarSizeSmall
                spacing: Theme.space2
                Layout.fillWidth: true
                Layout.bottomMargin: Theme.space2

                AppAvatar {
                    visible: root.initials !== ""
                    initials: root.initials
                    tone: "accent"
                    size: Theme.avatarSizeSmall
                }
                Repeater {
                    model: root.crumbs

                    RowLayout {
                        id: crumb

                        required property int index
                        required property string modelData

                        spacing: Theme.space2
                        Layout.fillWidth: true
                        Layout.maximumWidth: Math.ceil(implicitWidth)
                        Layout.minimumWidth: 0

                        Icon {
                            visible: crumb.index > 0
                            name: "chevron-right"
                            size: Theme.iconTiny
                            color: Theme.textFaint
                        }
                        AppLabel {
                            id: crumbLabel

                            readonly property bool linked: crumb.index === root.linkedCrumb

                            objectName: linked ? root.linkName : ""
                            text: crumb.modelData
                            font.weight: Theme.weightMedium
                            color: linked && (crumbHover.containsMouse || activeFocus) ? Theme.text : Theme.textMuted
                            activeFocusOnTab: linked
                            Accessible.role: linked ? Accessible.Button : Accessible.StaticText
                            Accessible.name: text
                            Layout.fillWidth: true
                            Keys.onReturnPressed: event => {
                                event.accepted = linked && !(event.modifiers & Qt.ControlModifier)
                                if (event.accepted)
                                    root.crumbClicked()
                            }
                            Keys.onEnterPressed: event => {
                                event.accepted = linked && !(event.modifiers & Qt.ControlModifier)
                                if (event.accepted)
                                    root.crumbClicked()
                            }
                            Keys.onSpacePressed: event => {
                                event.accepted = linked
                                if (linked)
                                    root.crumbClicked()
                            }
                            Component.onCompleted: if (linked) root.linkItem = crumbLabel

                            MouseArea {
                                id: crumbHover

                                anchors.fill: parent
                                enabled: crumbLabel.linked
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: root.crumbClicked()
                            }
                            FocusRing {
                                visible: crumbLabel.linked && crumbLabel.activeFocus
                                controlRadius: Theme.radiusMedium
                            }
                        }
                    }
                }
            }
            RowLayout {
                spacing: Theme.space3
                Layout.fillWidth: true
                Layout.minimumWidth: 0

                AppLabel {
                    text: root.title
                    role: "title"
                    Layout.fillWidth: true
                    Layout.maximumWidth: Math.ceil(implicitWidth)
                }
                RowLayout {
                    id: besideSlot

                    spacing: Theme.space2
                    Layout.alignment: Qt.AlignVCenter
                }
                Item {
                    visible: besideSlot.children.length > 0
                    Layout.fillWidth: true
                }
            }
            AppLabel {
                id: subtitleLabel

                visible: root.subtitle !== ""
                text: root.subtitle
                font.pixelSize: Theme.textName
                color: Theme.textMuted
                Layout.fillWidth: true
                Layout.topMargin: Theme.space1
            }
            RowLayout {
                id: detailSlot

                visible: children.length > 0
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                // As tall as the subtitle line it replaces, so the header does not change size.
                Layout.minimumHeight: Math.ceil(subtitleLabel.implicitHeight)
                Layout.topMargin: Theme.space1
            }
        }
        RowLayout {
            id: actionSlot

            spacing: Theme.space2
            Layout.fillWidth: false
            // As the reference: its top is 20 below the top of the header.
            Layout.alignment: Qt.AlignTop
            Layout.topMargin: Theme.space4 + Theme.space1
            Layout.maximumWidth: root.width * 0.5
            Layout.minimumWidth: 0
        }
    }
}
