pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Bridge
import NanoApp.Theme

// One row of the Runs list: when, experiment, name, sample, parameters (tabular digits), points,
// duration and how it ended. The words are the caller's. `outcome` is "done", "stopped", "failed",
// "interrupted" or "notsafe" (`outcomeText` is its word); `tags` are `{text, tone}` more tags after
// it ("Simulated", "No limits").
// Every column has a width the rows do not decide (the header takes the same), so a column never
// moves when runs come or go: When, Points and Time a fixed one (`widths`), the others a share of the
// rest of the row (`Theme.runColumns`). A text longer than its share ends in "…" and the tooltip
// says it whole. The outcome column is the exception: a tag is never cut, so it has a fixed width
// and a tag that does not fit beside the others wraps under them, the row growing.
AppRow {
    id: root

    property string when
    property string experiment
    // An analysis record: the experiment cell carries a small mark before its name.
    property bool analysis: false
    // The run's project (a column only in the list of all projects: `showProject`).
    property string projectName
    property bool showProject: false
    property string runName
    property string sample
    property string parameters
    property string points
    property string duration
    property string outcome
    property string outcomeText
    property var tags: []
    // The date in full, when `when` shows it the short way: the tooltip.
    property string whenLong
    // False in a narrow table: no Parameters column (the header leaves it out too).
    property bool roomy: true
    // The least width of each column, by the key of `Theme.runColumns` (the header's words).
    property var minimums: ({})
    // The width of the fixed columns (`when`, `points`, `duration`); without it, that of the text.
    property var widths: ({})
    // In selection of runs: marked by a bar in the well colour.
    property bool marked: false

    readonly property alias analysisMark: analysisMark
    readonly property alias nameCell: nameLabel
    readonly property alias sampleCell: sampleLabel
    readonly property alias parametersCell: parametersText
    readonly property alias pointsCell: pointsLabel
    readonly property alias durationCell: durationLabel
    readonly property var wordsOf: [whenLong !== "" ? whenLong : when, experiment, showProject ? projectName : "", runName, sample, parameters, points, duration, outcomeText]
        .concat(tags.map(tag => tag.text)).filter(word => word !== "")

    implicitHeight: Math.max(Theme.controlHeightLarge, outcomeCell.implicitHeight + Theme.space2 * 2)
    implicitWidth: Theme.windowMinWidth - Theme.sidebarWidth - Theme.contentPadding * 2
    leftPadding: Theme.space4
    // The menu button lies over the right end of the row: the last column stops short of it.
    rightPadding: hasMenu ? Theme.runRowInset : Theme.space4
    accessibleTitle: wordsOf.join(", ")
    Layout.fillWidth: true
    Layout.minimumWidth: 0

    background: Rectangle {
        color: root.selected ? Theme.surfaceSelected : root.down ? Theme.surfacePressed
            : root.hot || root.focusShown ? Theme.surfaceHover : Theme.clear
        Rectangle {
            anchors.bottom: parent.bottom
            width: parent.width
            height: Theme.borderWidth
            color: Theme.divider
        }
        Rectangle {
            visible: root.marked
            width: Theme.focusWidth
            height: parent.height
            color: Theme.accent
        }
        FocusRing {
            visible: root.focusShown
            outside: false
            controlRadius: 0
        }
    }

    // A text of one column: its share of the row, cut with "…" and told whole by the tooltip.
    component Cell: AppLabel {
        id: cell
        // Its share of the row (a value of `Theme.runColumns`) and its least width (one of `minimums`).
        property real share: -1
        property var least
        // A fixed column's width (a value of `widths`, else that of the text); negative: it takes a share.
        property real fixedWidth: -1
        // The tooltip's text: the text itself unless the caller knows a longer way to say it.
        property string full: subscripted ? Format.plain(quantity) : text
        elide: Text.ElideRight
        // A fixed column grows no wider than its width, and shrinks only in a window too narrow for all.
        Layout.fillWidth: true
        Layout.preferredWidth: fixedWidth < 0 ? 0 : fixedWidth
        Layout.maximumWidth: fixedWidth < 0 ? Number.POSITIVE_INFINITY : fixedWidth
        Layout.minimumWidth: least ?? 0
        Layout.horizontalStretchFactor: share
        readonly property alias hover: hover
        readonly property alias tip: tip
        HoverHandler {
            id: hover
        }
        AppToolTip {
            id: tip
            text: cell.full
            visible: hover.hovered && (cell.truncated || cell.full !== cell.text)
        }
    }

    contentItem: RowLayout {
        spacing: Theme.space2
        Cell {
            objectName: "when"
            fixedWidth: root.widths.when ?? implicitWidth
            least: root.minimums.when
            text: root.when
            full: root.whenLong !== "" ? root.whenLong : root.when
            color: Theme.textSecondary
            font.features: Theme.tabularDigits
        }
        RowLayout {
            spacing: Theme.space1
            Layout.fillWidth: true
            Layout.preferredWidth: 0
            Layout.minimumWidth: root.minimums.experiment ?? 0
            Layout.horizontalStretchFactor: Theme.runColumns.experiment
            Icon {
                id: analysisMark
                objectName: "analysisMark"
                visible: root.analysis
                name: "chart-line"
                size: Theme.iconTiny
                color: Theme.textSecondary
            }
            Cell {
                objectName: "experiment"
                text: root.experiment
            }
        }
        Cell {
            objectName: "project"
            share: Theme.runColumns.project
            least: root.minimums.project
            visible: root.showProject
            text: root.projectName
            color: Theme.textSecondary
        }
        Cell {
            id: nameLabel
            objectName: "runName"
            share: Theme.runColumns.name
            least: root.minimums.name
            text: root.runName
            font.weight: Theme.weightBold
        }
        Cell {
            id: sampleLabel
            objectName: "sample"
            share: Theme.runColumns.sample
            least: root.minimums.sample
            text: root.sample
            color: Theme.textSecondary
        }
        Cell {
            id: parametersText
            objectName: "parameters"
            visible: root.roomy
            share: Theme.runColumns.parameters
            least: root.minimums.parameters
            quantity: root.parameters
            role: "detail"
            color: Theme.textSecondary
            font.features: Theme.tabularDigits
        }
        Cell {
            id: pointsLabel
            objectName: "points"
            fixedWidth: root.widths.points ?? implicitWidth
            least: root.minimums.points
            text: root.points
            horizontalAlignment: Text.AlignRight
            font.features: Theme.tabularDigits
        }
        Cell {
            id: durationLabel
            objectName: "duration"
            fixedWidth: root.widths.duration ?? implicitWidth
            least: root.minimums.duration
            text: root.duration
            horizontalAlignment: Text.AlignRight
            color: Theme.textSecondary
            font.features: Theme.tabularDigits
        }
        Item {
            id: outcomeCell
            objectName: "outcome"
            implicitHeight: Math.max(Theme.tagHeight, tagsFlow.implicitHeight)
            Layout.preferredWidth: Theme.runOutcomeWidth
            Layout.alignment: Qt.AlignVCenter
            // The tags in a line; those that do not fit wrap under (a tag is never cut).
            Outcome {
                id: tagsFlow
                width: parent.width
                outcome: root.outcome
                outcomeText: root.outcomeText
                tags: root.tags
            }
        }
    }

    // The outcome and the tags after it.
    component Outcome: Flow {
        id: line
        property string outcome
        property string outcomeText
        property var tags: []

        spacing: Theme.space2

        Row {
            visible: line.outcome === "done"
            spacing: Theme.space1
            height: Theme.tagHeight

            Icon {
                anchors.verticalCenter: parent.verticalCenter
                name: "check"
                size: Theme.iconSmall
                color: Theme.success
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: line.outcomeText
                color: Theme.success
                font.family: Theme.fontFamily
                font.pixelSize: Theme.textBody
                font.weight: Theme.weightBold
            }
        }
        AppTag {
            objectName: "outcomeTag"
            visible: line.outcome !== "done" && line.outcome !== ""
            text: line.outcomeText
            tone: line.outcome === "stopped" || line.outcome === "interrupted" ? "warning" : "danger"
        }
        Repeater {
            model: line.tags

            AppTag {
                required property var modelData

                text: modelData.text
                tone: modelData.tone
            }
        }
    }
}
