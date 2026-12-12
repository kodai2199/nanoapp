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
    // What the state line says: why the bench is not ready, the channels without limits, those away from zero.
    required property var reasons
    required property var unlimited
    required property var away
    // The instruments' grid: where Tab goes from the last button.
    required property Item gridItem
    readonly property alias zeroButton: zeroButton
    readonly property alias mainButton: mainButton
    // The first stop after the crumbs.
    readonly property Item afterLinks: zeroButton.visible && zeroButton.enabled ? zeroButton
        : mainButton.visible ? mainButton : root.gridItem.visible ? root.gridItem : null

    signal overviewRequested
    signal mainActionRequested

    wrapTexts: true
    nextItem: root.afterLinks
    initials: Users.users.find(user => user.folder === Shell.user)?.initials ?? ""
    crumbs: [Shell.userName, Messages.projectCrumb(Shell.project)]
    linkedCrumbs: [0, 1]
    onCrumbPicked: index => index === 0 ? Bench.leave() : root.overviewRequested()
    title: qsTr("Bench")
    subtitle: BenchWords.nextText(Bench.todo, Bench.roles)

    detail: AppStateDot {
        id: statusDot
        objectName: "benchStatus"
        maxLines: 1
        status: Bench.opening ? "busy" : root.inRun ? "accent" : Bench.ready && root.unlimited.length === 0 && root.away.length === 0 ? "ok" : "warn"
        text: {
            if (Bench.opening)
                return qsTr("Opening the bench…")
            if (Bench.ready || root.inRun)
                return BenchWords.readyLine(root.inRun, Bench.roles)
            return root.reasons.length > 0 ? qsTr("Not ready · %1").arg(root.reasons.join(" · ")) : qsTr("Not ready")
        }
        Layout.fillWidth: true
    }

    AppButton {
        id: zeroButton
        objectName: "zeroButton"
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
            objectName: "zeroReason"
            text: BenchWords.zeroReason(root.inRun)
            visible: zeroHover.hovered && !zeroButton.enabled && !Bench.zeroing
        }
        KeyNavigation.backtab: root.lastLink ?? root.prevItem
        onClicked: Bench.zero()
    }
    AppButton {
        id: mainButton
        objectName: "mainButton"
        visible: Bench.todo.code !== ""
        text: BenchWords.nextVerb(Bench.todo.code)
        variant: "accent"
        large: true
        keys: Bench.todo.code === "experiments" || Bench.todo.code === "connect" ? [KeyLabels.enter] : Bench.todo.code === "add-instrument" ? [KeyLabels.ctrlI] : []
        onClicked: root.mainActionRequested()
    }
}
