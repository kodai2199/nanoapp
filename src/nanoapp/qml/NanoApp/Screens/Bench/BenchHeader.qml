pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Controls
import NanoApp.Bridge
import NanoApp.Screens

// The head of the bench: crumbs, title, what to do next, the state line, and at the end the zero button and the
// main button. Reads `Bench`; what a click means goes out as a signal and the screen decides.
AppContentHeader {
    id: root
    readonly property alias status: statusDot
    readonly property alias zeroReason: zeroReason
    objectName: "benchHeader"

    // A run has the instruments: the zero button is off then.
    required property bool inRun
    // What the state line says: why the bench is not ready.
    required property var reasons
    readonly property alias zeroButton: zeroButton
    readonly property alias experimentsButton: experimentsButton
    readonly property alias addButton: addButton
    // The first stop after the crumbs.
    readonly property Item afterLinks: zeroButton.visible && zeroButton.enabled ? zeroButton
        : experimentsButton

    signal overviewRequested
    signal experimentsRequested
    signal addRequested

    wrapTexts: true
    actionShare: 0.85 // three buttons
    nextItem: root.afterLinks
    initials: Users.users.find(user => user.folder === Shell.user)?.initials ?? ""
    crumbs: [Shell.userName, Messages.projectCrumb(Shell.project)]
    linkedCrumbs: [0, 1]
    onCrumbPicked: index => index === 0 ? Bench.leave() : root.overviewRequested()
    title: qsTr("Bench")
    subtitle: BenchWords.nextText(Bench.todo, [])

    detail: AppStateDot {
        id: statusDot
        objectName: "benchStatus"
        maxLines: 3
        status: Bench.opening ? "busy" : root.inRun ? "accent" : Bench.ready ? "ok" : "warn"
        text: {
            if (Bench.opening)
                return qsTr("Opening the bench…")
            if (Bench.ready || root.inRun)
                return BenchWords.readyLine(root.inRun, Bench.held)
            return root.reasons.length > 0 ? qsTr("Not ready · %1").arg(root.reasons.join(" · ")) : qsTr("Not ready")
        }
        Layout.fillWidth: true
    }

    AppButton {
        id: zeroButton
        text: Bench.zeroing && Bench.zeroRemaining > 0
            ? qsTr("All outputs to 0 V · %1").arg(BenchWords.estimate(Bench.zeroRemaining)) : qsTr("All outputs to 0 V")
        large: true
        enabled: Bench.canZero && !Bench.zeroing && !root.inRun
        busy: Bench.zeroing
        HoverHandler {
            id: zeroHover
        }
        AppToolTip {
            id: zeroReason
            text: BenchWords.zeroReason(root.inRun)
            visible: zeroHover.hovered && !zeroButton.enabled && !Bench.zeroing
        }
        KeyNavigation.backtab: root.lastLink ?? root.prevItem
        onClicked: Bench.zero()
    }
    // "Go to experiments" is white (plain), like "All outputs to 0 V"; "Add instrument" is beside it.
    AppButton {
        id: experimentsButton
        objectName: "experimentsButton"
        text: qsTr("Go to experiments")
        large: true
        onClicked: root.experimentsRequested()
    }
    AppButton {
        id: addButton
        objectName: "addInstrumentButton"
        text: qsTr("Add instrument")
        large: true
        enabled: !root.inRun
        keys: [KeyLabels.ctrlI]
        onClicked: root.addRequested()
    }
}
