pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls

// One numbered section of the experiment's page: its number and title, a summary line shown only while it
// is folded (never before the step is done), and a tick once it is complete. While a run holds the page (`folded`) the section is a thin
// row, and a click (or its button) opens it in place; the fields inside are read-only then, as the page
// locks them. Sections exist before they have content: a run folds and fills them, never reshuffles them.
ColumnLayout {
    id: root
    property int number: 1
    property string title
    // shown only while `ready`: a step not done, or being edited, has none
    property string summary
    // complete: the tick
    property bool ready: false
    property bool folded: false
    // the person opened a folded row
    property bool opened: false
    readonly property bool open: !root.folded || root.opened
    readonly property alias head: head
    readonly property alias numberLabel: numberLabel
    readonly property alias titleLabel: titleLabel
    readonly property alias summaryLabel: summaryLabel
    readonly property alias readyTag: readyTag
    readonly property alias toggle: toggle
    readonly property alias body: body
    default property alias content: body.data

    onFoldedChanged: root.opened = false

    spacing: Theme.space3
    Layout.fillWidth: true
    Layout.minimumWidth: 0

    RowLayout {
        id: head
        spacing: Theme.space2
        Layout.fillWidth: true
        Layout.minimumWidth: 0

        TapHandler {
            enabled: root.folded
            onTapped: root.opened = !root.opened
        }
        AppLabel {
            id: numberLabel
            text: root.number
            role: "name"
            color: Theme.accentText
        }
        AppLabel {
            id: titleLabel
            text: root.title
            role: "name"
        }
        AppLabel {
            id: summaryLabel
            visible: root.summary !== "" && root.folded
            text: root.summary
            role: "muted"
            elide: Text.ElideRight
            Layout.fillWidth: true
            Layout.minimumWidth: 0
        }
        Item {
            visible: !summaryLabel.visible
            Layout.fillWidth: true
        }
        AppTag {
            id: readyTag
            objectName: "sectionReady"
            visible: root.ready && !root.folded
            text: qsTr("✓ Ready")
            tone: "success"
        }
        AppButton {
            id: toggle
            objectName: "sectionToggle"
            visible: root.folded
            text: root.opened ? qsTr("Hide") : qsTr("Show")
            Accessible.description: root.title
            variant: "quiet"
            small: true
            onClicked: root.opened = !root.opened
        }
    }
    ColumnLayout {
        id: body
        visible: root.open
        spacing: Theme.space4
        Layout.fillWidth: true
        Layout.minimumWidth: 0
    }
}
