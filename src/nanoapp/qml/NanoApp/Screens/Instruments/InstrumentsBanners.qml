pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge
import NanoApp.Screens

// What the instruments say above its instruments: the problems, the last refusal, the outputs that are not safe, the
// opening line, the empty state of no driver (the one of no instrument is in `InstrumentsList`). The screen holds the refusal.
ColumnLayout {
    id: root
    readonly property Item problems: problemRepeater
    readonly property alias messageBanner: messageBanner
    readonly property alias notSafeMessage: notSafeMessage
    readonly property alias openingLine: openingLine
    readonly property alias noDriverState: noDriverState
    readonly property alias refreshButton: refreshButton
    readonly property alias showSimulated: showSimulated

    // The last refusal's sentence; "" when none.
    required property string message
    // The way out the refusal offers ("" none): its words, and `messageAction` is its click.
    required property string messageActionText
    // The outputs the instruments could not make safe, and the banner that tells them.
    required property var notSafe
    required property var notSafeBanner
    // The core finds no driver at all.
    required property bool noDriver

    signal messageClosed
    signal messageAction

    // The layout adds its spacing even when it is empty, so it is shown only when a child is (a child's own
    // `visible` is false while the layout is hidden, so they are not read here).
    visible: Instruments.problems.length > 0 || root.message !== "" || root.notSafe.length > 0 || Instruments.opening
        || root.noDriver || (Instruments.active && Instruments.instruments.length === 0)
    spacing: Theme.space3

    Repeater {
        id: problemRepeater
        model: Instruments.problems

        AppMessage {
            required property var modelData

            tone: "warning"
            text: Messages.said(modelData)
            Layout.fillWidth: true
        }
    }
    AppMessage {
        id: messageBanner
        objectName: "instrumentsMessage"
        visible: root.message !== ""
        tone: "error"
        text: root.message
        actionLabel: root.messageActionText
        onAction: root.messageAction()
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
        onAction: Instruments.zero()
        Layout.fillWidth: true
    }

    AppStateDot {
        id: openingLine
        visible: Instruments.opening
        quiet: true
        status: "busy"
        text: qsTr("Opening the instruments…")
        Layout.fillWidth: true
    }
    AppLabel {
        objectName: "openingPreparing"
        visible: Instruments.opening && Instruments.openingProgress.step !== undefined
        text: ExperimentWords.preparing(Instruments.openingProgress, qsTr("Preparing…"), "")
        role: "detail"
        wrap: true
        Layout.fillWidth: true
    }

    AppEmptyState {
        id: noDriverState
        visible: root.noDriver
        iconName: "info"
        title: qsTr("No instrument models to choose from")
        text: qsTr("Instrument models come in plugins. NanoApp looks for plugins in %1.")
            .arg(Instruments.pluginFolders.join(", "))
        Layout.fillWidth: true
        Layout.preferredHeight: implicitHeight + Theme.space6

        AppButton {
            id: refreshButton
            objectName: "refreshButton"
            text: qsTr("Refresh")
            onClicked: Instruments.reload()
        }
        AppButton {
            id: showSimulated
            visible: !Settings.showSimulated
            text: qsTr("Show simulated instruments")
            onClicked: Settings.setShowSimulated(true)
        }
    }
}
