pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Bridge
import NanoApp.Theme
import NanoApp.Controls

// One plot the compared runs share: its title, the plot's switches, and the plot with a curve per run and the
// legend. `entry` is one of `Compare.plots`. The switches are the feed's own, so the L key on the plot and
// the switch here agree.
AppCard {
    id: root

    property var entry: null
    quantities: true
    // The window's height, and what the page's scrolling area shows of it: the card takes `Theme.plotShare` of the first,
    // less when the second could not show it whole with a margin under it.
    property real windowHeight
    property real viewHeight
    readonly property real fittedHeight: Theme.plotCardHeight(root.windowHeight, root.viewHeight, Theme.space3)
    readonly property Item plotItem: plot
    readonly property Item logSwitch: switches.logSwitch
    readonly property Item fitSwitch: switches.fitSwitch
    readonly property Item outsideNote: note
    title: root.entry === null ? "" : root.entry.titleLabels
        ? RunWords.plotTitle(root.entry.titleLabels.ys, root.entry.titleLabels.x) : root.entry.title
    padding: Theme.space3
    spacing: Theme.space3 * 2
    headingName: "compareTitle"
    implicitWidth: Theme.cardMinWidth * 2
    implicitHeight: root.fittedHeight
    stretched: true
    actions: AppPlotSwitches {
        id: switches
        feed: plot.feed
        entry: root.entry
    }

    AppPlot {
        id: plot
        feed: root.entry ? root.entry.feed : null
        curves: root.entry?.series ?? []
        y2Feed: root.entry?.y2Feed ?? null
        style: root.entry?.style ?? "line" // lint-ok: a code, not shown
        refs: root.entry?.refs ?? []
        logXAllowed: switches.logXSwitch.visible
        othersText: RunWords.othersText
        accessibleTitle: Format.plain(root.title)
        emptyText: qsTr("No points were saved")
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Layout.fillHeight: true
    }
    AppLabel {
        id: note
        objectName: "outsideNote"
        visible: plot.outsideText !== ""
        text: plot.outsideText
        role: "muted"
    }
}
