pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls

// The plot of a run and the line that says how it ended. `plots`: a list of `{title, feed, logY}` (a PlotFeed
// each); a chooser shows when there are several (Alt+1 to Alt+9), and a switch turns the log axis on and off.
// The result line above the plot says `resultText` and `resultDetail` in `resultTone` ("done", "stopped",
// "failed" or "notsafe"); `details` (a failure's detail text) opens under it with Details and goes to
// `copyDetails` with Copy details. Buttons declared inside the card sit in the result line.
Rectangle {
    id: root
    objectName: "runPlotCard"

    property var plots: []
    property int currentPlot: 0
    property string resultTone: "done"  // lint-ok: a code or a format, not shown
    property string resultText
    property string resultDetail
    property string details
    // Before a run: the plot's title and `idleText` ("Not started") above it, no result line.
    property bool idle: false
    property string idleText
    property bool detailsOpen: false
    // A quiet line under the result (what an export wrote), with one action next to it.
    property string noteText
    property string noteAction
    // A run that goes: the progress (`progressLeft`, `progressMiddle`, `progressRight`, `progressValue`, -1 for
    // no bar) takes the result line's place above the plot.
    property bool going: false
    property string progressLeft
    property string progressMiddle
    property string progressRight
    property real progressValue: -1
    property string emptyText: qsTr("No points were saved")
    default property alias actions: result.actions
    readonly property alias plotItem: plot
    readonly property var chosen: plots[Math.min(currentPlot, plots.length - 1)] ?? null
    signal copyDetails
    signal noteActivated

    // widest plot title, as the chooser draws it
    property real titleWidth: 0
    function measureTitles() {
        let widest = 0
        for (let i = 0; i < titleProbes.count; i++)
            widest = Math.max(widest, titleProbes.itemAt(i)?.implicitWidth ?? 0)
        titleWidth = Math.ceil(widest)
    }

    function choose(index) {
        if (index >= 0 && index < plots.length)
            currentPlot = index
    }

    implicitHeight: column.implicitHeight
    implicitWidth: Theme.cardMinWidth * 2
    radius: Theme.radiusLarge
    color: Theme.surfaceCard
    border.width: Theme.borderWidth
    border.color: Theme.divider
    Layout.fillWidth: true
    Layout.minimumWidth: 0
    Layout.alignment: Qt.AlignTop
    Accessible.role: Accessible.Grouping
    Accessible.name: resultText

    Keys.onPressed: event => {
        if (event.modifiers === Qt.AltModifier && event.key >= Qt.Key_1 && event.key <= Qt.Key_9) {
            root.choose(event.key - Qt.Key_1)
            event.accepted = true
        }
    }
    onPlotsChanged: if (currentPlot >= plots.length) currentPlot = 0

    Repeater {
        id: titleProbes
        model: root.plots
        AppLabel {
            required property var modelData
            visible: false
            text: modelData.title
            role: "detail"
            font.weight: Theme.weightBold
            onImplicitWidthChanged: root.measureTitles()
        }
        onCountChanged: root.measureTitles()
    }

    ColumnLayout {
        id: column
        width: parent.width
        height: parent.height
        spacing: 0

        RowLayout {
            visible: root.plots.length > 1 || root.chosen !== null || root.idle
            spacing: Theme.space3
            Layout.fillWidth: true
            Layout.margins: Theme.space3

            AppSegmented {
                objectName: "plotChooser"
                visible: root.plots.length > 1
                label: qsTr("Plot")
                model: root.plots.map((entry, index) => ({ value: index, text: entry.title }))
                currentValue: root.currentPlot
                onActivated: value => root.choose(value)
                // equal segments, each wide enough for the longest title (never elided)
                implicitWidth: root.plots.length * (root.titleWidth + Theme.space4) + Theme.focusWidth * 2
                Layout.maximumWidth: column.width - Theme.space7 * 3
            }
            AppLabel {
                objectName: "idleTitle"
                visible: root.idle && root.plots.length <= 1
                text: root.chosen ? root.chosen.title : ""
                role: "name"
                elide: Text.ElideRight
                Layout.fillWidth: true
                Layout.minimumWidth: 0
            }
            Item {
                visible: !(root.idle && root.plots.length <= 1)
                Layout.fillWidth: true
            }
            AppLabel {
                objectName: "idleText"
                visible: root.idle
                text: root.idleText
                role: "muted"
            }
            AppSwitch {
                id: logSwitch
                objectName: "logSwitch"
                visible: root.chosen !== null && !root.idle
                label: qsTr("Log")
                labelBefore: true
                checked: plot.feed ? plot.feed.logY : false
                onToggled: {
                    if (plot.feed)
                        plot.feed.logY = checked
                    checked = Qt.binding(() => plot.feed ? plot.feed.logY : false)
                }
            }
        }
        Rectangle {
            implicitHeight: Theme.focusWidth
            color: root.idle || root.going ? Theme.divider : root.resultTone === "done" ? Theme.success : root.resultTone === "stopped" ? Theme.warning : Theme.danger
            Layout.fillWidth: true
        }
        AppProgress {
            objectName: "runProgress"
            visible: root.going
            leftText: root.progressLeft
            middleText: root.progressMiddle
            rightText: root.progressRight
            value: root.progressValue
            Layout.fillWidth: true
            Layout.margins: Theme.space3
            Layout.minimumWidth: 0
        }
        AppResultLine {
            id: result
            objectName: "runResult"
            visible: !root.idle && !root.going
            tone: root.resultTone
            text: root.resultText
            detail: root.resultDetail
            actionsBelow: true
            Layout.fillWidth: true
            Layout.margins: Theme.space3
            Layout.minimumWidth: 0

            AppButton {
                objectName: "detailsButton"
                visible: root.details !== ""
                text: qsTr("Details")
                small: true
                onClicked: root.detailsOpen = !root.detailsOpen
            }
            AppButton {
                objectName: "copyDetailsButton"
                visible: root.details !== ""
                text: qsTr("Copy details")
                small: true
                onClicked: root.copyDetails()
            }
        }
        RowLayout {
            visible: root.noteText !== "" && !root.idle && !root.going
            spacing: Theme.space2
            Layout.fillWidth: true
            Layout.leftMargin: Theme.space3
            Layout.rightMargin: Theme.space3
            Layout.bottomMargin: Theme.space3

            AppLabel {
                objectName: "exportNote"
                text: root.noteText
                role: "detail"
                color: Theme.textSecondary
                elide: Text.ElideMiddle
                Layout.fillWidth: true
                Layout.minimumWidth: 0
            }
            AppButton {
                objectName: "exportNoteShow"
                text: root.noteAction
                variant: "quiet"
                small: true
                onClicked: root.noteActivated()
            }
        }
        Rectangle {
            objectName: "detailsBlock"
            visible: root.detailsOpen && root.details !== ""
            implicitHeight: detailsText.implicitHeight + Theme.space3 * 2
            radius: Theme.radiusMedium
            color: Theme.surfaceSide
            border.width: Theme.borderWidth
            border.color: Theme.divider
            Layout.fillWidth: true
            Layout.leftMargin: Theme.space3
            Layout.rightMargin: Theme.space3
            Layout.bottomMargin: Theme.space3

            Text {
                id: detailsText
                objectName: "detailsText"
                x: Theme.space3
                y: Theme.space3
                width: parent.width - Theme.space3 * 2
                text: root.details
                wrapMode: Text.Wrap
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: Theme.textDetail
                font.features: Theme.tabularDigits
            }
        }
        AppPlot {
            id: plot
            objectName: "runPlot"
            feed: root.chosen ? root.chosen.feed : null
            accessibleTitle: root.chosen ? root.chosen.title : ""
            emptyText: root.emptyText
            visible: root.chosen !== null
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.preferredHeight: Theme.cardHeight * 2 + Theme.space7
            Layout.fillHeight: true
            Layout.margins: Theme.space3
        }
    }
}
