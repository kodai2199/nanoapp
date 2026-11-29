import QtQuick
import QtQuick.Controls.Basic
import NanoApp.Theme

// A switch with its label: Space toggles it, a click too. `labelBefore` puts the label on the left of the
// switch (the queue's "Hold after this run"), else it follows it. `checked` and `toggled` are the Switch's.
Switch {
    id: root

    property string label
    property bool labelBefore: false

    text: label
    spacing: Theme.space2
    leftPadding: 0
    rightPadding: 0
    topPadding: 0
    bottomPadding: 0
    implicitHeight: Theme.controlHeightSmall
    implicitWidth: track.width + (label !== "" ? Theme.space2 + words.implicitWidth : 0)
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus

    Accessible.name: label
    Accessible.role: Accessible.CheckBox
    Accessible.checkable: true
    Accessible.checked: checked
    Accessible.focusable: true

    indicator: Rectangle {
        id: track

        objectName: "track"
        x: root.labelBefore ? root.width - width : 0
        y: (root.height - height) / 2
        width: Theme.space6
        height: Theme.space4 + Theme.focusWidth
        radius: height / 2
        color: !root.enabled ? Theme.surfaceSunken
            : root.checked ? Theme.accent
            : root.hovered ? Theme.textMuted : Theme.outline
        opacity: root.enabled ? 1 : 0.6

        Rectangle {
            objectName: "thumb"
            x: root.checked ? parent.width - width - 2 : 2
            y: 2
            width: parent.height - Theme.space1
            height: width
            radius: width / 2
            color: Theme.markStroke

            Behavior on x {
                NumberAnimation {
                    duration: Theme.durationFast
                }
            }
        }

        FocusRing {
            visible: root.visualFocus
            controlRadius: track.radius
        }
    }

    contentItem: Text {
        id: words

        leftPadding: root.labelBefore ? 0 : track.width + root.spacing
        rightPadding: root.labelBefore ? track.width + root.spacing : 0
        text: root.text
        elide: Text.ElideRight
        verticalAlignment: Text.AlignVCenter
        color: root.enabled ? Theme.text : Theme.textDisabled
        font.family: Theme.fontFamily
        font.pixelSize: Theme.textBody
    }
}
