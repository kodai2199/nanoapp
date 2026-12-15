pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// "Next run · <experiment>": a side sheet from the right, opened from the runs queue's list ("Add another run…")
// on any page. It hosts the set-up of the experiment chosen in it and adds the run to the queue without leaving
// the page. On a narrow window it covers the page. Esc closes it.
//
// The set-up is a component given to it: `setup`, by default the experiment page's own (`ExperimentSetup`: the same
// headings, preview and fields). When a run goes, the form is its record: the sheet opens it as the page's copy for
// the next run does, and puts the values back once it closes.
Popup {
    id: root
    objectName: "nextRunSheet"

    property Component setup: experimentSetup
    // What the last refusal of the queue said, and which add was asked for here.
    property string error
    readonly property bool narrow: root.parent ? root.parent.width < Theme.sidebarFoldBelow : false
    readonly property var choices: Experiments.offers.filter(offer => !Messages.has(offer.problem)).map(offer => ({ value: offer.ref, text: offer.name }))
    readonly property alias addButton: addButton
    readonly property alias closeButton: closeButton
    readonly property alias experimentBox: experimentBox
    readonly property alias body: body
    readonly property alias host: host
    readonly property alias titleLabel: title
    readonly property alias errorLine: errorLine
    property Item previousFocus
    // The values of a form that was locked, as they were when the sheet opened it; none otherwise.
    property var was: null

    parent: Overlay.overlay
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape
    padding: Theme.space5
    x: root.parent ? root.parent.width - width : 0
    y: 0
    width: root.parent ? (root.narrow ? root.parent.width : Math.min(Math.round(root.parent.width / 2), Theme.sheetMaxWidth)) : Theme.finderWidth
    height: root.parent ? root.parent.height : implicitHeight

    // The copy for the next run is shut: what changed goes back to the run's own values.
    function putBack(): void {
        if (root.was === null)
            return
        for (const name of Object.keys(root.was)) {
            if (String(Run.values[name]) !== String(root.was[name]))
                Run.setValue(name, root.was[name])
        }
        Run.setNext(false)
        root.was = null
    }
    // Add what the form says to the runs queue.
    function add(): void {
        root.error = ""
        Queue.add()
    }

    onAboutToShow: {
        root.error = ""
        root.previousFocus = root.parent.Window.activeFocusItem
        if (Run.locked) {
            root.was = Object.assign({}, Run.values)
            Run.setNext(true)
        }
    }
    onOpened: experimentBox.forceActiveFocus(Qt.TabFocusReason)
    onClosed: {
        root.putBack()
        const back = root.previousFocus
        root.previousFocus = null
        if (back && back.visible)
            back.forceActiveFocus(Qt.TabFocusReason)
    }

    Connections {
        target: Queue
        function onDone(action) {
            if (action === "add" && root.opened)
                root.close()
        }
        function onRefusedProblem(action, problem) {
            if (action === "add" && root.opened)
                root.error = ExperimentWords.queueRefusal(action, problem)
        }
    }

    enter: Transition {
        NumberAnimation {
            property: "x"
            from: root.parent ? root.parent.width : 0
            to: root.parent ? root.parent.width - root.width : 0
            duration: Theme.durationNormal
        }
    }
    exit: Transition {
        NumberAnimation {
            property: "x"
            to: root.parent ? root.parent.width : 0
            duration: Theme.durationFast
        }
    }
    Overlay.modal: Rectangle {
        color: Theme.scrim
    }
    background: Rectangle {
        color: Theme.surfaceOverlay
        border.width: Theme.borderWidth
        border.color: Theme.dividerStrong

        AppShadow {
            radius: 0
        }
    }
    contentItem: ColumnLayout {
        spacing: Theme.space4
        Accessible.role: Accessible.Dialog
        Accessible.name: title.text

        AppLabel {
            id: title
            objectName: "nextRunTitle"
            text: qsTr("Next run · %1").arg(Run.experiment.name ?? "")
            role: "number"
            Layout.fillWidth: true
        }
        AppComboBox {
            id: experimentBox
            objectName: "nextRunExperiment"
            label: qsTr("Experiment")
            model: root.choices
            currentValue: Run.experiment.ref ?? ""
            onActivated: value => {
                if (value !== Run.experiment.ref)
                    Experiments.choose(value)
            }
            Layout.fillWidth: true
        }
        AppScroller {
            id: body
            objectName: "nextRunBody"
            clip: contentHeight > height
            contentHeight: host.implicitHeight
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0

            Loader {
                id: host
                objectName: "nextRunSetup"
                width: body.width
                sourceComponent: root.setup
            }
        }
        AppLabel {
            id: errorLine
            objectName: "nextRunError"
            visible: root.error !== ""
            text: root.error
            color: Theme.danger
            wrap: true
            Layout.fillWidth: true
        }
        RowLayout {
            spacing: Theme.space2
            Layout.alignment: Qt.AlignRight

            AppButton {
                id: closeButton
                objectName: "nextRunClose"
                text: qsTr("Close")
                onClicked: root.close()
            }
            AppButton {
                id: addButton
                objectName: "nextRunAdd"
                text: qsTr("Add to runs queue")
                variant: "accent"
                enabled: !Queue.busy && (Run.experiment.ref ?? "") !== ""
                onClicked: root.add()
            }
        }
    }

    // The set-up it hosts: the experiment page's own, for the experiment chosen here.
    Component {
        id: experimentSetup

        ExperimentSetup {
            onAddRequested: root.add()
        }
    }
}
