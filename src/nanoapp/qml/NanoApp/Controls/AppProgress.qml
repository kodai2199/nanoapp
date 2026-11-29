import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// A thin progress bar with a line of text above it, made of the parts the caller gives: `leftText` ("47 of 81
// points"), `middleText` ("00:38 elapsed") and `rightText` ("about 00:26 left"). `value` is 0..1, or -1 when the
// total is not known: then no bar is drawn at all (a bar that moves on its own would invent progress).
ColumnLayout {
    id: root

    property string leftText
    property string middleText
    property string rightText
    property real value: -1
    readonly property bool barShown: value >= 0
    readonly property var parts: [leftText, middleText, rightText].filter(part => part !== "")

    spacing: Theme.space2
    implicitWidth: Theme.cardMinWidth

    Accessible.role: Accessible.ProgressBar
    Accessible.name: parts.join(", ")

    RowLayout {
        spacing: Theme.space2
        Layout.fillWidth: true

        AppLabel {
            objectName: "leftText"
            visible: root.leftText !== ""
            text: root.leftText
            color: Theme.textSecondary
            Layout.minimumWidth: 0
            Layout.maximumWidth: Math.ceil(implicitWidth)
            Layout.fillWidth: true
        }
        AppLabel {
            visible: root.leftText !== "" && root.middleText !== ""
            text: "·"
            color: Theme.textFaint
            Layout.fillWidth: false
        }
        AppLabel {
            objectName: "middleText"
            visible: root.middleText !== ""
            text: root.middleText
            color: Theme.textSecondary
            Layout.maximumWidth: Math.ceil(implicitWidth)
            Layout.fillWidth: true
        }
        AppLabel {
            visible: root.rightText !== "" && (root.leftText !== "" || root.middleText !== "")
            text: "·"
            color: Theme.textFaint
            Layout.fillWidth: false
        }
        AppLabel {
            objectName: "rightText"
            visible: root.rightText !== ""
            text: root.rightText
            color: Theme.textSecondary
            Layout.maximumWidth: Math.ceil(implicitWidth)
            Layout.fillWidth: true
        }
        Item {
            Layout.fillWidth: true
            Layout.preferredWidth: 0
        }
    }

    Rectangle {
        id: track

        objectName: "bar"
        visible: root.barShown
        color: Theme.divider
        Layout.fillWidth: true
        Layout.preferredHeight: Theme.space1 - Theme.borderWidth

        Rectangle {
            objectName: "fill"
            width: parent.width * Math.max(0, Math.min(1, root.value))
            height: parent.height
            color: Theme.accent
        }
    }
}
