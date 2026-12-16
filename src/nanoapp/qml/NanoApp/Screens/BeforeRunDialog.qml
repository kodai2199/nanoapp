pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// "Before this run" (F9): an experiment that declares a summary is asked for it when Start is pressed
// (`Run.confirming`), and the lines it gives (`Run.confirmation`, in the app's language) are shown here with
// the sample. Start (Ctrl+Enter, or the button; a plain Enter never starts) begins the run with these lines;
// Cancel and Esc start nothing. The dialog follows the bridge: it opens while `Run.confirming` and goes when the
// bridge drops the question (answered, refused or stale: the page words the refusal).
AppDialog {
    id: root

    objectName: "beforeRunDialog"

    // The lines are not in yet: the plugin's worker is still making them (an empty answer is an answer).
    readonly property alias sampleLine: sampleLine
    readonly property alias busyRow: busyRow
    readonly property alias noneLine: noneLine
    readonly property alias lines: lines
    readonly property alias cancelButton: cancelButton
    readonly property alias startButton: startButton
    readonly property bool waiting: Run.confirming && !Run.confirmReady

    title: qsTr("Before this run")
    // Never on Start: a plain Enter on the dialog does nothing, a keyboard user Tabs to Start.
    initialFocus: cancelButton
    width: parent ? Math.min(Theme.finderWidth, parent.width - Theme.space6 * 2) : Theme.finderWidth

    function sync() {
        if (Run.confirming && !root.opened)
            root.open()
        else if (!Run.confirming && root.visible)
            root.close()
    }

    function accept() {
        if (Run.confirming && !root.waiting)
            Run.confirmStart()
    }

    Component.onCompleted: root.sync()
    // Esc, or any other way it closes while the question is still open: nothing starts.
    onAboutToHide: if (Run.confirming) Run.cancelConfirm()

    Connections {
        target: Run
        function onConfirmingChanged() { root.sync() }
    }

    // Ctrl+Enter: the key the page starts with. The dialog is a popup, so the page never hears it.
    readonly property AppActions acceptKeys: AppActions {
        enabled: root.opened
        actions: [
            { id: "accept", key: "Ctrl+Return", silent: true, global: true, run: () => root.accept() }, // lint-ok: a key sequence, not shown
            { id: "accept-keypad", key: "Ctrl+Enter", silent: true, global: true, run: () => root.accept() } // lint-ok: a key sequence, not shown
        ]
    }

    AppLabel {
        id: sampleLine
        visible: Run.sample !== ""
        text: qsTr("Sample: %1").arg(Run.sample)
        color: Theme.textSecondary
        wrap: true
        Layout.fillWidth: true
        Layout.minimumWidth: 0
    }
    RowLayout {
        id: busyRow
        objectName: "confirmBusy"
        visible: root.waiting
        spacing: Theme.space3
        Layout.fillWidth: true

        AppBusy {
            running: root.waiting
            Layout.alignment: Qt.AlignVCenter
        }
        AppLabel {
            text: qsTr("Preparing the summary…")
            color: Theme.textSecondary
            Layout.fillWidth: true
            Layout.minimumWidth: 0
        }
    }
    AppLabel {
        id: noneLine
        objectName: "confirmNone"
        visible: Run.confirming && Run.confirmReady && Run.confirmation.length === 0
        text: ExperimentWords.nothingToConfirm()
        color: Theme.textSecondary
        wrap: true
        Layout.fillWidth: true
        Layout.minimumWidth: 0
    }
    Repeater {
        id: lines
        model: Run.confirmation

        AppLabel {
            required property string modelData

            objectName: "confirmLine"
            text: modelData
            textFormat: Text.PlainText  // a plugin's words, not markup
            wrap: true
            Layout.fillWidth: true
            Layout.minimumWidth: 0
        }
    }

    buttons: [
        AppButton {
            id: cancelButton

            objectName: "confirmCancel"
            text: qsTr("Cancel")
            onClicked: Run.cancelConfirm()
        },
        AppButton {
            id: startButton
            objectName: "confirmStart"
            text: qsTr("Start")
            variant: "accent"
            busy: root.waiting
            enterClicks: false
            keys: [KeyLabels.ctrlEnter]
            onClicked: root.accept()
        }
    ]
}
