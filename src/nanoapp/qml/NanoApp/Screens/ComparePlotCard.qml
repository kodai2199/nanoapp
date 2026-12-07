pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls

// One plot the compared runs share: its title, a Linear / Log choice for the y axis, and the plot with a curve
// per run and the legend. `entry` is one of `Compare.plots`; `place` its index there (what `Compare.setLogY`
// takes). The scale is the feed's own, so the L key on the plot and the choice here agree.
Rectangle {
    id: root
    objectName: "comparePlotCard"

    property var entry: null
    property int place: 0
    readonly property Item plotItem: plot
    readonly property Item scaleItem: scale
    readonly property bool log: root.entry !== null && root.entry.feed ? root.entry.feed.logY : false
    readonly property string title: root.entry !== null && root.entry.titleLabels
        ? RunWords.plotTitle(root.entry.titleLabels.ys, root.entry.titleLabels.x) : ""
    signal scaleChosen(bool log)

    implicitHeight: column.implicitHeight
    implicitWidth: Theme.cardMinWidth * 2
    radius: Theme.radiusLarge
    color: Theme.surfaceCard
    border.width: Theme.borderWidth
    border.color: Theme.divider
    Layout.fillWidth: true
    Layout.minimumWidth: 0
    Accessible.role: Accessible.Grouping
    Accessible.name: root.title

    ColumnLayout {
        id: column
        width: parent.width
        spacing: 0

        RowLayout {
            spacing: Theme.space3
            Layout.fillWidth: true
            Layout.margins: Theme.space3

            AppLabel {
                objectName: "compareTitle"
                text: root.title
                role: "name"
                elide: Text.ElideRight
                Layout.fillWidth: true
                Layout.minimumWidth: 0
            }
            AppSegmented {
                id: scale
                objectName: "compareScale"
                label: qsTr("Y axis")
                model: [
                    { value: false, text: qsTr("Linear") },
                    { value: true, text: qsTr("Log") }
                ]
                currentValue: root.log
                onActivated: value => root.scaleChosen(value)
            }
        }
        AppPlot {
            id: plot
            objectName: "comparePlot"
            feed: root.entry ? root.entry.feed : null
            curves: root.entry?.series ?? []
            othersText: RunWords.othersText
            accessibleTitle: root.title
            emptyText: qsTr("No points were saved")
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.preferredHeight: Theme.cardHeight * 2 + Theme.space7
            Layout.margins: Theme.space3
        }
    }
}
