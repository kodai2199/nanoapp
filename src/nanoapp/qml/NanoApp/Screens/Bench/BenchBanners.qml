pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge
import NanoApp.Screens

// What the bench says above its instruments: the problems, the last refusal, the outputs that are not safe, the
// opening line, the empty states (no driver, a bench with no instrument yet). The screen holds the refusal.
ColumnLayout {
    id: root
    readonly property Item problems: problemRepeater
    readonly property alias messageBanner: messageBanner
    readonly property alias notSafeMessage: notSafeMessage
    readonly property alias openingLine: openingLine
    readonly property alias noDriverState: noDriverState
    readonly property alias refreshButton: refreshButton
    readonly property alias showSimulated: showSimulated
    readonly property alias steps: firstSteps

    // The last refusal's sentence; "" when none.
    required property string message
    // The outputs the bench could not make safe, and the banner that tells them.
    required property var notSafe
    required property var notSafeBanner
    // The core finds no driver at all.
    required property bool noDriver

    signal messageClosed

    // The layout adds its spacing even when it is empty, so it is shown only when a child is (a child's own
    // `visible` is false while the layout is hidden, so they are not read here).
    visible: Bench.problems.length > 0 || root.message !== "" || root.notSafe.length > 0 || Bench.opening
        || root.noDriver || (Bench.active && Bench.instruments.length === 0)
    spacing: Theme.space3

    Repeater {
        id: problemRepeater
        model: Bench.problems

        AppMessage {
            required property var modelData

            objectName: "benchProblem"
            tone: "warning"
            text: BenchWords.problem(modelData)
            Layout.fillWidth: true
        }
    }
    AppMessage {
        id: messageBanner
        objectName: "benchMessage"
        visible: root.message !== ""
        tone: "error"
        text: root.message
        closeLabel: qsTr("Close")
        onClosed: root.messageClosed()
        Layout.fillWidth: true
    }
    AppMessage {
        id: notSafeMessage
        objectName: "notSafeMessage"
        visible: root.notSafe.length > 0
        tone: "error"
        text: root.notSafeBanner.text
        actionLabel: root.notSafeBanner.back ? qsTr("All outputs to 0 V") : qsTr("Try again")
        actionButton.objectName: "notSafeAction"
        onAction: Bench.zero()
        Layout.fillWidth: true
    }

    AppStateDot {
        id: openingLine
        objectName: "openingLine"
        visible: Bench.opening
        quiet: true
        status: "busy"
        text: qsTr("Opening the bench…")
        Layout.fillWidth: true
    }

    AppEmptyState {
        id: noDriverState
        objectName: "noDriver"
        visible: root.noDriver
        iconName: "info"
        title: qsTr("No instrument models to choose from")
        text: qsTr("Instrument models come in plugins. NanoApp looks for plugins in %1.")
            .arg(Bench.pluginFolders.join(", "))
        Layout.fillWidth: true
        Layout.preferredHeight: implicitHeight + Theme.space6

        AppButton {
            id: refreshButton
            objectName: "refreshButton"
            text: qsTr("Refresh")
            onClicked: Bench.reload()
        }
        AppButton {
            id: showSimulated
            objectName: "showSimulated"
            visible: !Settings.showSimulated
            text: qsTr("Show simulated instruments")
            onClicked: Settings.setShowSimulated(true)
        }
    }

    AppSteps {
        id: firstSteps
        objectName: "benchSteps"
        visible: Bench.active && !root.noDriver && Bench.instruments.length === 0
        Layout.fillWidth: true
        Layout.maximumWidth: Theme.finderWidth
        steps: [
            { title: qsTr("Add an instrument"), text: qsTr("Find one, or give its address."), state: "current" },
            { title: qsTr("Choose channels"), text: qsTr("Say which channel each role of the project uses."), state: "todo" },
            { title: qsTr("Set limits"), text: qsTr("The most each channel may be asked for."), state: "todo" }
        ]
    }
}
