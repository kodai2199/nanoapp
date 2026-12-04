import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme

// The band across the top of the content for "NOT safe": a danger fill, an icon, the text and one button.
// The text and the button's words are the caller's, and so is the decision to show it (`visible`); the band
// itself works nothing out. (The bench screen's inline message could adopt this later; it is left alone.)
Rectangle {
    id: root

    property string text
    property string actionLabel
    property alias actionButton: actionItem
    // Room kept free at the right, for the window buttons when the band is at the window's top.
    property int rightInset: 0
    signal action

    implicitHeight: Math.max(row.implicitHeight, Theme.controlHeightSmall) + Theme.space3 * 2
    implicitWidth: row.implicitWidth + Theme.space4 * 2
    color: Theme.dangerFill

    Accessible.role: Accessible.AlertMessage
    Accessible.name: text

    RowLayout {
        id: row

        anchors.fill: parent
        anchors.leftMargin: Theme.space4
        anchors.rightMargin: Theme.space4 + root.rightInset
        spacing: Theme.space3

        Icon {
            name: "circle-alert"
            color: Theme.dangerFillText
            Layout.alignment: Qt.AlignVCenter
        }
        AppLabel {
            objectName: "bannerText"
            text: root.text
            wrap: true
            color: Theme.dangerFillText
            font.weight: Theme.weightBold
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignVCenter
        }
        Button {
            id: actionItem

            objectName: "bannerAction"
            visible: root.actionLabel !== ""
            text: root.actionLabel
            implicitHeight: Theme.controlHeightSmall
            padding: 0
            horizontalPadding: 0
            implicitWidth: Math.max(implicitHeight, label.implicitWidth)
            hoverEnabled: true
            focusPolicy: Qt.StrongFocus
            Layout.alignment: Qt.AlignVCenter
            Layout.maximumWidth: Math.floor(root.width / 2)
            Layout.minimumWidth: Math.min(implicitWidth, Layout.maximumWidth)
            Accessible.name: text
            onClicked: root.action()

            contentItem: Text {
                id: label

                text: actionItem.text
                leftPadding: Theme.space4
                rightPadding: Theme.space4
                elide: Text.ElideRight
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
                color: Theme.dangerFill
                font.family: Theme.fontFamily
                font.pixelSize: Theme.textBody
                font.weight: Theme.weightBold
            }
            background: Rectangle {
                radius: Theme.radiusMedium - Theme.focusWidth
                color: Theme.markStroke
                opacity: actionItem.down ? 0.8 : actionItem.hovered ? 0.92 : 1

                FocusRing {
                    visible: actionItem.visualFocus
                    controlRadius: parent.radius
                }
            }
        }
    }
}
