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
    // The same failure as `{code, value}` facts: the block shows one labelled line each, else `details` as it is.
    property var detailFacts: []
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
    // the plot that shows: the line plot, or the map of a `kind: "map"` entry
    readonly property Item plotItem: isMap ? mapPlot : plot
    readonly property var chosen: plots[Math.min(currentPlot, plots.length - 1)] ?? null
    readonly property bool isMap: chosen !== null && chosen.kind === "map"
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

    // "Ids, Ig against Vg": the names the bridge gives (in the app's language), worded in RunWords; a
    // map is titled as its declaration says.
    function titleOf(entry) {
        const labels = entry.titleLabels
        if (entry.kind === "map" && labels && entry.title === labels.ys[0])
            return RunWords.mapTitle(labels.ys[0], labels.x, entry.map.y)
        return entry.kind === "lines" && labels && labels.ys.length > 0
            ? RunWords.plotTitle(labels.ys, labels.x) : entry.title
    }
    function keyOf(index) {
        return KeyLabels.alt + " " + (index + 1)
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
        Row {
            id: probe
            required property int index
            required property var modelData
            visible: false
            spacing: Theme.space2
            onImplicitWidthChanged: root.measureTitles()
            AppLabel {
                text: root.titleOf(probe.modelData)
                role: "detail"
                font.weight: Theme.weightBold
            }
            AppKeys {
                small: true
                keys: [root.keyOf(probe.index)]
            }
        }
        onCountChanged: root.measureTitles()
    }

    ColumnLayout {
        id: column
        width: parent.width
        height: parent.height
        spacing: 0

        // chooser and switch on one row (the spacer between them takes a gap too); the switch goes under the chooser when the two do not fit
        GridLayout {
            id: header
            objectName: "plotHeader"
            // what shares the row with the chooser: the switch, or the idle note
            readonly property real sideWidth: switches.visible ? switches.implicitWidth : idleNote.visible ? idleNote.implicitWidth : 0
            readonly property bool wrapped: chooser.visible && sideWidth > 0
                && chooser.implicitWidth + columnSpacing * 2 + sideWidth > column.width - Theme.space3 * 2
            visible: root.plots.length > 1 || root.chosen !== null || root.idle
            columns: wrapped ? 1 : 5
            columnSpacing: Theme.space3
            rowSpacing: Theme.space2
            Layout.fillWidth: true
            Layout.margins: Theme.space3

            AppSegmented {
                id: chooser
                objectName: "plotChooser"
                visible: root.plots.length > 1
                label: qsTr("Plot")
                model: root.plots.map((entry, index) => ({ value: index, text: root.titleOf(entry), keys: [root.keyOf(index)] }))
                currentValue: root.currentPlot
                onActivated: value => root.choose(value)
                // equal segments, each wide enough for the longest title (never elided)
                readonly property real rowWidth: root.plots.length * (root.titleWidth + Theme.space4) + Theme.focusWidth * 2
                // titles too long side by side: one under the other
                stacked: rowWidth > column.width - Theme.space3 * 2
                implicitWidth: stacked ? root.titleWidth + Theme.space4 + Theme.focusWidth * 2 : rowWidth
                Layout.maximumWidth: header.wrapped ? column.width - Theme.space3 * 2 : column.width - Theme.space3 * 2 - header.columnSpacing - header.sideWidth
            }
            AppLabel {
                objectName: "idleTitle"
                visible: root.idle && root.plots.length <= 1
                text: root.chosen ? root.titleOf(root.chosen) : ""
                role: "name"
                elide: Text.ElideRight
                Layout.fillWidth: true
                Layout.minimumWidth: 0
            }
            Item {
                visible: !header.wrapped && !(root.idle && root.plots.length <= 1)
                Layout.fillWidth: true
            }
            AppLabel {
                id: idleNote
                objectName: "idleText"
                visible: root.idle
                text: root.idleText
                role: "muted"
            }
            RowLayout {
                id: switches
                visible: root.chosen !== null && !root.idle
                spacing: 0
                // wrapped under the chooser it takes the row, and the switches go to the card's right edge
                Layout.fillWidth: header.wrapped
                Layout.minimumWidth: 0
                Layout.alignment: Qt.AlignRight
                Item {
                    Layout.fillWidth: true
                }
                // only a plot whose declaration has a log x axis can turn it off and on again
                AppSwitch {
                    id: logXSwitch
                    objectName: "logXSwitch"
                    visible: root.chosen !== null && root.chosen.logX === true
                    label: qsTr("Logarithmic x axis")
                    labelBefore: true
                    keys: [KeyLabels.shiftL]
                    checked: plot.feed ? plot.feed.logX : false
                    onToggled: {
                        if (plot.feed)
                            plot.feed.logX = checked
                        checked = Qt.binding(() => plot.feed ? plot.feed.logX : false)
                    }
                }
                AppSwitch {
                    id: logSwitch
                    objectName: "logSwitch"
                    visible: root.chosen !== null && !root.idle && !root.isMap
                    Layout.leftMargin: logXSwitch.visible ? Theme.space4 : 0
                    label: logXSwitch.visible ? qsTr("Logarithmic y axis") : qsTr("Logarithmic scale")
                    labelBefore: true
                    keys: [KeyLabels.l]
                    checked: plot.feed ? plot.feed.logY : false
                    onToggled: {
                        if (plot.feed)
                            plot.feed.logY = checked
                        checked = Qt.binding(() => plot.feed ? plot.feed.logY : false)
                    }
                }
            }
        }
        Rectangle {
            objectName: "resultRule"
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
            implicitHeight: (factList.visible ? factList.implicitHeight : detailsText.implicitHeight) + Theme.space3 * 2
            radius: Theme.radiusMedium
            color: Theme.surfaceSide
            border.width: Theme.borderWidth
            border.color: Theme.divider
            Layout.fillWidth: true
            Layout.leftMargin: Theme.space3
            Layout.rightMargin: Theme.space3
            Layout.bottomMargin: Theme.space3

            // one labelled line per fact; the labels share the width of the widest
            Column {
                id: factList
                objectName: "detailFacts"
                visible: root.detailFacts.length > 0
                x: Theme.space3
                y: Theme.space3
                width: parent.width - Theme.space3 * 2
                spacing: Theme.space1
                property real labelWidth: 0
                function measure() {
                    let widest = 0
                    for (let i = 0; i < probes.count; i++)
                        widest = Math.max(widest, probes.itemAt(i)?.implicitWidth ?? 0)
                    labelWidth = Math.ceil(widest)
                }

                Repeater {
                    id: probes
                    model: root.detailFacts
                    AppLabel {
                        required property var modelData
                        visible: false
                        text: RunWords.factLabel(modelData.code)
                        role: "muted"
                        onImplicitWidthChanged: factList.measure()
                    }
                    onCountChanged: factList.measure()
                }
                Repeater {
                    model: root.detailFacts
                    Row {
                        id: fact
                        required property var modelData
                        width: factList.width
                        spacing: Theme.space3
                        AppLabel {
                            objectName: "detailFactName"
                            width: factList.labelWidth
                            text: RunWords.factLabel(fact.modelData.code)
                            role: "muted"
                        }
                        Text {
                            objectName: "detailFactValue"
                            width: fact.width - factList.labelWidth - fact.spacing
                            text: RunWords.factValue(fact.modelData.code, fact.modelData.value)
                            wrapMode: Text.Wrap
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.textDetail
                            font.features: Theme.tabularDigits
                        }
                    }
                }
            }
            Text {
                id: detailsText
                objectName: "detailsText"
                visible: !factList.visible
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
            feed: root.chosen && !root.isMap ? root.chosen.feed : null
            curves: root.chosen?.series ?? []
            othersText: RunWords.othersText
            logXAllowed: logXSwitch.visible
            accessibleTitle: root.chosen ? root.titleOf(root.chosen) : ""
            emptyText: root.emptyText
            visible: root.chosen !== null && !root.isMap
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.preferredHeight: Theme.cardHeight * 2 + Theme.space7
            Layout.fillHeight: true
            Layout.margins: Theme.space3
        }

        AppMap {
            id: mapPlot
            objectName: "runMap"
            feed: root.isMap ? root.chosen.feed : null
            accessibleTitle: root.chosen ? root.titleOf(root.chosen) : ""
            emptyText: root.emptyText
            visible: root.isMap
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.preferredHeight: Theme.cardHeight * 3
            // a tall page does not stretch the map: its cells stay near square
            Layout.maximumHeight: Theme.cardHeight * 4
            Layout.alignment: Qt.AlignTop
            Layout.fillHeight: true
            Layout.margins: Theme.space3
        }
    }
}
