pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Bridge
import NanoApp.Theme
import NanoApp.Controls

// One plot the compared runs share: its title, a Linear / Log choice for the y axis, and the plot with a curve
// per run and the legend. `entry` is one of `Compare.plots`; `place` its index there (what `Compare.setLogY`
// takes). The scale is the feed's own, so the L key on the plot and the choice here agree.
AppCard {
    id: root

    property var entry: null
    quantities: true
    property int place: 0
    // The window's height, and what the page's scrolling area shows of it: the card takes `Theme.plotShare` of the first,
    // less when the second could not show it whole with a margin under it.
    property real windowHeight
    property real viewHeight
    readonly property real fittedHeight: Theme.plotCardHeight(root.windowHeight, root.viewHeight, Theme.space3)
    readonly property Item plotItem: plot
    readonly property Item scaleItem: scale
    readonly property bool log: root.entry !== null && root.entry.feed ? root.entry.feed.logY : false
    title: root.entry === null ? "" : root.entry.titleLabels
        ? RunWords.plotTitle(root.entry.titleLabels.ys, root.entry.titleLabels.x) : root.entry.title
    signal scaleChosen(bool log)

    padding: Theme.space3
    spacing: Theme.space3 * 2
    headingName: "compareTitle"
    implicitWidth: Theme.cardMinWidth * 2
    implicitHeight: root.fittedHeight
    stretched: true
    actions: AppSegmented {
        id: scale
        label: qsTr("Y axis")
        model: [
            { value: false, text: qsTr("Linear") },
            { value: true, text: qsTr("Log") }
        ]
        currentValue: root.log
        onActivated: value => root.scaleChosen(value)
    }

    AppPlot {
        id: plot
        feed: root.entry ? root.entry.feed : null
        curves: root.entry?.series ?? []
        othersText: RunWords.othersText
        accessibleTitle: Format.plain(root.title)
        emptyText: qsTr("No points were saved")
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Layout.fillHeight: true
    }
}
