pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Controls
import NanoApp.Bridge
import NanoApp.Screens

// The head of the instruments: crumbs, title, what to do next, the state line, and at the end the zero button and the
// main button. Reads `Instruments`; what a click means goes out as a signal and the screen decides.
AppContentHeader {
    id: root
    readonly property alias status: statusDot
    readonly property alias zeroReason: zeroReason
    readonly property alias zeroFloor: zeroFloor
    objectName: "instrumentsHeader"

    // A run has the instruments: the zero button is off then.
    required property bool inRun
    // The title row needs the room: the buttons say less.
    readonly property bool narrow: root.width < 900
    // What the state line says: why the instruments are not ready.
    required property var reasons
    readonly property alias zeroButton: zeroButton
    readonly property alias experimentsButton: experimentsButton
    readonly property alias refreshButton: refreshButton
    readonly property alias addButton: addButton
    readonly property alias countsLabel: countsLabel
    // The first stop after the crumbs.
    readonly property Item afterLinks: zeroButton.visible && zeroButton.enabled ? zeroButton
        : experimentsButton

    signal overviewRequested
    signal experimentsRequested
    signal addRequested

    wrapTexts: true
    actionShare: 0.85 // three buttons
    nextItem: refreshButton.enabled ? refreshButton : root.afterLinks
    initials: Users.users.find(user => user.folder === Shell.user)?.initials ?? ""
    crumbs: [Shell.userName, Messages.projectCrumb(Shell.project)]
    linkedCrumbs: [0, 1]
    onCrumbPicked: index => index === 0 ? Instruments.leave() : root.overviewRequested()
    title: qsTr("Instruments")
    // "2 connected · 3 channels", beside the title once there is an instrument.
    beside: AppLabel {
        id: countsLabel
        objectName: "instrumentCounts"
        // It gives way when the title, the queue chip and the buttons leave it no room.
        visible: Instruments.instruments.length > 0 && implicitWidth <= root.besideRoom
        text: InstrumentsWords.counts(Instruments.instruments)
        role: "detail"
    }
    subtitle: InstrumentsWords.nextText(Instruments.todo, [])

    detail: [
    AppStateDot {
        id: statusDot
        objectName: "instrumentsStatus"
        maxLines: 3
        status: Instruments.opening ? "busy" : root.inRun ? "accent" : Instruments.ready ? "ok" : "warn"
        text: {
            if (Instruments.opening)
                return qsTr("Opening the instruments…")
            if (Instruments.ready || root.inRun)
                return InstrumentsWords.readyLine(root.inRun, Instruments.held)
            return root.reasons.length > 0 ? qsTr("Not ready · %1").arg(root.reasons.join(" · ")) : qsTr("Not ready")
        }
        Layout.fillWidth: true
        Layout.maximumWidth: Math.ceil(implicitWidth)
    },
    // Quiet, beside the state line: it opens the instruments again, or says why it cannot.
    AppButton {
        id: refreshButton
        objectName: "headerRefreshButton"
        text: qsTr("Refresh")
        variant: "quiet"
        small: true
        Layout.minimumWidth: implicitWidth  // the state line wraps before this is cut
        enabled: !Instruments.opening && !Instruments.closing && !Instruments.zeroing && !Instruments.stuck && !root.inRun
        KeyNavigation.backtab: root.lastLink ?? root.prevItem
        onClicked: Instruments.reload()
        HoverHandler {
            id: refreshHover
        }
        AppToolTip {
            objectName: "refreshReason"
            text: root.inRun ? InstrumentsWords.zeroReason(true)
                : Instruments.opening ? qsTr("Opening the instruments…") : qsTr("Bringing outputs to zero…")
            visible: refreshHover.hovered && !refreshButton.enabled
        }
    },
    Item { Layout.fillWidth: true }  // the button stays by the state it follows
    ]

    AppButton {
        id: zeroButton
        text: Instruments.zeroing && Instruments.zeroWaiting.length > 0
            ? qsTr("Waiting for %1 to connect").arg(Instruments.zeroWaiting.join(", "))
            : Instruments.zeroing && Instruments.zeroRemaining > 0
            ? (root.narrow ? qsTr("To 0 V · %1") : qsTr("All outputs to 0 V · %1")).arg(InstrumentsWords.estimate(Instruments.zeroRemaining))
            : qsTr("All outputs to 0 V")
        large: true
        enabled: Instruments.canZero && !Instruments.zeroing && !root.inRun
        busy: Instruments.zeroing
        HoverHandler {
            id: zeroHover
        }
        AppToolTip {
            id: zeroReason
            text: InstrumentsWords.zeroReason(root.inRun)
            visible: zeroHover.hovered && !zeroButton.enabled && !Instruments.zeroing
        }
        // The SINE OUT cannot be 0: say where it goes before it starts.
        AppToolTip {
            id: zeroFloor
            objectName: "zeroFloor"
            readonly property string said: InstrumentsWords.zeroFloorText(Instruments.held)
            text: said
            visible: zeroHover.hovered && zeroButton.enabled && said !== ""
        }
        KeyNavigation.backtab: refreshButton.enabled ? refreshButton : root.lastLink ?? root.prevItem
        KeyNavigation.tab: experimentsButton  // else Refresh, pointed at from here, goes nowhere while this is off
        onClicked: Instruments.zero()
    }
    // "Go to experiments" is white (plain), like "All outputs to 0 V"; "Add instrument" is the main (blue) button.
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
        variant: "accent"
        large: true
        enabled: !root.inRun && Instruments.active  // the add sheet needs the instruments open; the status line says "Opening…"
        keys: root.narrow ? [] : [KeyLabels.ctrlI]  // the hints say the key
        onClicked: root.addRequested()
    }
}
