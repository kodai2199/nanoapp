pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Screens

// One numbered card of the experiment's page: its number in a circle, its title, the grey summary
// only while it is folded (never while it is being filled in), and a tick once it is complete. A
// folded card is a thin row: `editable` gives it an Edit button (Connections, once confirmed),
// otherwise Show opens it in place, read-only (the run holds the page). Sections exist before
// their content: a run folds and fills them, never reshuffles them.
Rectangle {
    id: root

    property int number: 1
    property string title
    // shown only while `folded`: a step not done, or being edited, has none
    property string summary
    // complete: tick, and a green number
    property bool ready: false
    // what keeps the step from being ready (a step before it): a warning tag says it, instead of "Ready"
    property string held
    // what keeps Start off, when this card holds it: the tag says it in red (before `held` and "Ready"); `reasonAction`
    // is its way out, a button beside the tag
    property string reason
    property string reasonAction
    property bool folded: false
    // the folded row asks to be opened with Edit, not Show
    property bool editable: false
    // the number's circle: "success" (green), "accent" (blue) or "muted" (grey)
    property string tone: root.ready ? "success" : "accent"
    // the person opened a row folded by a run
    property bool opened: false
    // somebody types in it: a run the queue starts does not fold it under their hands
    property bool typing: false
    // what in the body keeps Start off and is cured there: the card stands open for it, as a heading of
    // parameters does for a wrong field (`RunParametersCard.openWrong`); the person can still fold it
    property var wanting: []
    property var knownWanting: []
    readonly property bool open: !root.folded || root.opened
    readonly property alias head: head
    readonly property alias numberLabel: numberLabel
    readonly property alias titleLabel: titleLabel
    readonly property alias summaryLabel: summaryLabel
    readonly property alias readyTag: readyTag
    readonly property alias reasonButton: reasonButton
    readonly property alias toggle: toggle
    readonly property alias editButton: editButton
    readonly property alias body: body
    default property alias content: body.data
    // beside the tick, while the card is open (Reset to defaults)
    property alias actions: actions.data
    // at the right of the folded row (＋ Queue another run)
    property alias foldedActions: foldedActions.data
    readonly property real pad: Theme.space4
    // between the items of the body
    property real bodySpacing: Theme.space4
    // a folded row is thin
    readonly property real padY: root.folded && !root.opened ? Theme.space2 : root.pad

    signal editRequested
    signal reasonActionRequested(string action)

    onFoldedChanged: root.opened = root.folded && (root.typing || root.wanting.length > 0)
    onWantingChanged: {
        if (root.wanting.some(name => !root.knownWanting.includes(name)))
            root.opened = true
        else if (root.wanting.length === 0 && root.knownWanting.length > 0)
            root.opened = root.folded && root.typing
        root.knownWanting = root.wanting
    }
    implicitHeight: column.implicitHeight + root.padY * 2
    radius: Theme.radiusLarge
    color: Theme.surfaceCard
    border.width: Theme.borderWidth
    border.color: Theme.divider
    Layout.fillWidth: true
    Layout.minimumWidth: 0

    ColumnLayout {
        id: column
        x: root.pad
        y: root.padY
        width: root.width - root.pad * 2
        height: root.height - root.padY * 2
        spacing: Theme.space3

        RowLayout {
            id: head
            spacing: Theme.space3
            Layout.fillWidth: true
            Layout.minimumWidth: 0

            TapHandler {
                enabled: root.folded && !root.editable
                onTapped: root.opened = !root.opened
            }
            Rectangle {
                implicitWidth: Theme.space5 - Theme.space1 / 2
                implicitHeight: implicitWidth
                radius: Theme.radiusFull
                color: root.tone === "success" ? Theme.success : root.tone === "muted" ? Theme.textFaint : Theme.accent

                AppLabel {
                    id: numberLabel
                    anchors.centerIn: parent
                    text: root.number
                    role: "small"
                    font.bold: true
                    color: Theme.accentContrast
                }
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
                wrap: true
                Layout.fillWidth: true
                Layout.preferredWidth: 0
            }
            Item {
                visible: !summaryLabel.visible
                Layout.fillWidth: true
            }
            RowLayout {
                id: foldedActions
                visible: root.folded
                spacing: Theme.space2
                Layout.fillWidth: false
            }
            AppTag {
                id: readyTag
                objectName: "sectionReady"
                visible: root.reason !== "" || ((root.ready || root.held !== "") && !root.folded)
                text: root.reason !== "" ? root.reason : root.held !== "" ? root.held : qsTr("✓ Ready")
                tone: root.reason !== "" ? "danger" : root.held !== "" ? "warning" : "success"
            }
            AppButton {
                id: reasonButton
                objectName: "sectionReason"
                visible: root.reason !== "" && root.reasonAction !== ""
                text: ExperimentWords.actionText(root.reasonAction)
                variant: "quiet"
                small: true
                Layout.fillWidth: false
                onClicked: root.reasonActionRequested(root.reasonAction)
            }
            RowLayout {
                id: actions
                visible: !root.folded
                spacing: Theme.space2
                Layout.fillWidth: false
            }
            AppButton {
                id: editButton
                objectName: "sectionEdit"
                visible: root.folded && root.editable
                Layout.fillWidth: false
                text: qsTr("Edit")
                Accessible.description: root.title
                small: true
                onClicked: root.editRequested()
            }
            AppButton {
                id: toggle
                objectName: "sectionToggle"
                visible: root.folded && (!root.editable || root.opened)
                Layout.fillWidth: false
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
            spacing: root.bodySpacing
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumWidth: 0
        }
    }
}
