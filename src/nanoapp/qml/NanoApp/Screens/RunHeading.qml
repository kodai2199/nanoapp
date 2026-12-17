import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
// The heading of a heading of parameters: its name, and "Show more" while it is folded or "Show less"
// while it is open. Space or Enter on the button (or a click) asks for the change; the card folds.
ColumnLayout {
    id: root

    property string label
    property bool open: true
    readonly property alias heading: headingLabel
    readonly property alias toggle: toggleButton

    signal foldAsked

    spacing: Theme.space2
    Layout.fillWidth: true
    Layout.minimumWidth: 0

    RowLayout {
        spacing: Theme.space2

        HoverHandler {
            id: hover
        }
        Layout.fillWidth: true
        Layout.minimumWidth: 0

        AppLabel {
            id: headingLabel
            objectName: "headingLabel"
            text: root.label
            role: "strong"
            elide: Text.ElideRight
            Layout.fillWidth: true
            Layout.minimumWidth: 0
        }
        AppButton {
            id: toggleButton
            // quiet while the heading is open and not pointed at (the mockup has none); still a Tab stop
            opacity: root.open && !hover.hovered && !activeFocus ? 0 : 1
            objectName: "headingToggle"
            text: root.open ? qsTr("Show less") : qsTr("Show more")
            Accessible.description: root.label
            variant: "quiet"
            small: true
            onClicked: root.foldAsked()
        }
    }
}
