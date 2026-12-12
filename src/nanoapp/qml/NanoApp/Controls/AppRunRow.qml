import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// One row of the Runs list: when, experiment, name, sample, the parameters (tabular digits), points, duration and
// how it ended. The words are the caller's. `ending` is "done", "stopped", "failed", "interrupted" or "notsafe"
// (`endingText` its word); `tags` are `{text, tone}` more tags after it ("Simulated", "No limits"). The
// fixed columns keep their width, so rows line up with a header; the name, the project, the experiment and
// the parameters share the rest and elide, the tags never do: the ending column is as wide as its tags need
// (up to a share of the row) and a tag that does not fit beside the others wraps under them, the row growing.
// A number is never cut: the duration and points columns are as wide as their longest value (the points
// column hides, header and cells, when that does not fit). A header is never cut: a shown column is at least
// as wide as its header word. The run's name is its identity, so it takes room first: up to its widest
// (capped), then the project, then the experiment, and the parameters get what is left. In a narrow row the
// parameters give way first, then the points, then the date goes short ("7 mag 12:05"), then the experiment
// elides its values and, last, hides with its header; the project of the list of all projects never hides.
// Names and projects are cut in the middle, or so that the part where they differ from the most alike other
// stays (`nameKeep`, `projectKeep`); sample, duration and ending keep their width. The gap after the date is
// never under the standard one.
AppRow {
    id: root

    property string when
    property string experiment
    // An analysis record: the experiment cell carries a small mark before its name.
    property bool analysis: false
    readonly property int markWidth: Theme.iconTiny + Theme.space1
    // The run's project (a column only in the list of all projects: `showProject`).
    property string projectName
    property bool showProject: false
    property string runName
    property string sample
    property string parameters
    property string points
    property string duration
    property string ending
    property string endingText
    readonly property alias analysisMark: analysisMark
    readonly property alias nameCell: nameLabel
    readonly property alias sampleCell: sampleLabel
    readonly property alias parametersCell: parametersText
    readonly property alias parametersHover: parametersHover
    readonly property alias parametersTip: parametersTip
    readonly property alias pointsCell: pointsLabel
    readonly property alias durationCell: durationLabel
    property var tags: []

    // Widths of the fixed columns: a header uses the same.
    readonly property int whenWidth: whenCompact ? whenShortWidth : whenFullWidth
    // The date whole or, when the row is short, the short way (`whenCompact`, set by the screen from its
    // probe row); the screen measures both. `whenLong` is the date in full: tooltip and accessible text.
    property int whenFullWidth: 128
    property int whenShortWidth: 128
    property bool whenCompact: false
    property string whenLong
    // The gap after the date is never under the standard one, however close the columns are packed.
    readonly property int whenPad: Theme.space1
    readonly property real whenMargin: Theme.space2 - columnGap
    readonly property int projectBase: 52
    // What the project column wants (its widest name) and the least it keeps (the header word).
    property int projectWidth: projectBase
    property int projectMinWidth: projectBase
    // In the selection of several runs: marked by a bar as well as by the colour.
    property bool marked: false
    // The name column: at least the header word (`nameMinWidth`) and, of the widest name (`nameNeed`, up to
    // `nameCap`), what `nameFloor` allows; it grows first, before the project, the experiment and the parameters.
    readonly property int nameBase: 40
    readonly property real nameFloor: Theme.space7 * 2
    readonly property real nameCap: Theme.space7 * 5
    property int nameMinWidth: nameBase
    property real nameNeed: nameFull.advanceWidth
    readonly property real nameLeast: Math.max(nameMinWidth, Math.min(nameNeed, nameFloor))
    // Where the name, and the project, first differ from the most alike other of the list (the screen
    // tells; 0 unknown), and what each shows in its column.
    property int nameKeep: 0
    property int projectKeep: 0
    readonly property string nameShown: elided(nameMetrics, runName, nameKeep, nameColumn, 0)
    readonly property string projectShown: elided(projectMetrics, projectName, projectKeep, projectColumn, projectHead)
    // Letters of a project's beginning that stay when it is cut: its first word, whole, up to 12
    // ("Graphene…2026", not "Gra…026"), at least 6.
    readonly property int projectHead: Math.min(12, Math.max(6, projectName.search(/\s|$/)))
    readonly property int sampleBase: 52
    property int sampleWidth: sampleBase
    readonly property int pointsBase: 44
    property int pointsWidth: pointsBase
    // The Points column goes when the others, at their least, leave it no room (after the parameters): the
    // screen reads `pointsFit` of its probe row and tells every row.
    property bool pointsOn: true
    readonly property int durationBase: 48
    property int durationWidth: durationBase
    // Space between columns (the header's too): closes up to a least when the columns need the room, before any
    // header word is cut. The screen reads it of its probe row and tells every row.
    property real columnGap: Math.max(Theme.space1, Math.min(Theme.space2,
        Math.floor((fixedRoom - widthsLeast - (parametersOn ? parametersMinWidth : 0)) / gapCount)))
    // What the ending and the experiment columns want: the screen sets the widest of its rows (so all
    // rows line up with the header); alone, a row asks for its own. `endingSingle` is the widest single
    // tag: the column is never narrower, a tag is never cut.
    property real endingNeed: cell.need
    property real endingSingle: cell.widest
    property real experimentNeed: experimentLabel.implicitWidth + (analysis ? markWidth : 0)
    // The parameters keep at least their header word, and a little more so that they never vanish.
    readonly property real parametersFloor: !parametersOn ? 0 : showProject ? parametersMinWidth : Math.max(parametersMinWidth, Theme.space7 * 2)
    // Columns give way in order when the row is short, each deciding on the others' least: Parameters,
    // then Points (both hide, header and cells), then the date goes short, then the Experiment elides
    // its values (never below its header word) and, last, hides with its header. The Project column of
    // the list of all projects never hides. The screen reads the probe row and tells every row.
    property bool parametersOn: true
    property bool experimentOn: true
    readonly property bool hasProject: showProject
    readonly property bool parametersFit: fixedRoom - leastOf(whenFullWidth, true, showProject, experimentMinWidth) - parametersMinWidth
        - Theme.space2 * gapsOf(true, showProject, true) >= 0
    readonly property bool pointsFit: fixedRoom - leastOf(whenFullWidth, true, showProject, experimentMinWidth)
        - Theme.space2 * gapsOf(true, showProject, true) >= 0
    // The date goes short by the width of the window alone, the columns counted as in the list of all
    // projects: both scopes show it the same way at a size. It stays whole only while the Experiment,
    // too, keeps its name whole (up to `experimentCap`).
    readonly property real experimentCap: Theme.space7 * 4
    readonly property real experimentWant: Math.max(experimentMinWidth, Math.min(experimentNeed, experimentCap))
    readonly property bool pointsFitWide: fixedRoom - leastOf(whenFullWidth, true, true, experimentMinWidth)
        - Theme.space2 * gapsOf(true, true, true) >= 0
    readonly property bool whenFit: fixedRoom - leastOf(whenFullWidth, pointsFitWide, true, experimentWant)
        - Theme.space2 * gapsOf(pointsFitWide, true, true) >= 0
    readonly property bool experimentFit: fits(showProject, true)

    // What the columns that stay ask for at least (gaps apart; the date's own gap counted at its widest).
    function leastOf(whenW, pointsIn, projectIn, experimentW) {
        return whenW + whenPad + nameLeast + sampleWidth + (pointsIn ? pointsWidth : 0) + durationWidth + endingSingle
            + experimentW + (projectIn ? projectMinWidth : 0)
    }
    // Gaps between columns shown (the Parameters spot counts, filled or not).
    function gapsOf(pointsIn, projectIn, experimentIn) {
        return 5 + (pointsIn ? 1 : 0) + (projectIn ? 1 : 0) + (experimentIn ? 1 : 0)
    }
    // The columns fit at their least widths and with the gaps closed up.
    function fits(projectIn, experimentIn) {
        return fixedRoom - leastOf(whenWidth, pointsOn, projectIn, experimentIn ? experimentMinWidth : 0) - (parametersOn ? parametersMinWidth : 0)
            - Theme.space1 * gapsOf(pointsOn, projectIn, experimentIn) >= 0
    }
    // `text` as it shows in `width`: whole, or cut. Where `keep` (the place it first differs from the
    // most alike other text of the list, 0 when unknown) lies far in, the part from just before it
    // stays and the beginning gives way, so that texts told apart late stay apart; else it is cut in the middle.
    // At least `head` letters of the beginning stay with it (the tail draws in from its left when they do not fit; with no part to keep, the end of the text follows them).
    function elided(metrics, text, keep, width, head) {
        const room = width - 1
        if (metrics.font.pixelSize <= 0 || room <= 0 || metrics.advanceWidth(text) <= room)
            return text
        const least = metrics.advanceWidth(text.slice(0, head) + "…")
        for (let from = Math.max(0, keep - 2); from > 0 && from <= keep; from++) {
            const tail = text.slice(from)
            const left = room - metrics.advanceWidth(tail)
            if (left >= least)
                return metrics.elidedText(text.slice(0, from), Qt.ElideRight, left) + tail
        }
        if (head > 0 && metrics.advanceWidth(text.slice(0, head) + "…") <= room) {
            const start = text.slice(0, head)
            return start + metrics.elidedText(text.slice(head), Qt.ElideLeft, room - metrics.advanceWidth(start))
        }
        return metrics.elidedText(text, Qt.ElideMiddle, room)
    }
    readonly property int gapCount: gapsOf(pointsOn, hasProject, experimentOn)
    readonly property real widthsLeast: leastOf(whenWidth, pointsOn, hasProject, experimentFloor)
    readonly property real fixedRoom: width - leftPadding - rightPadding
    readonly property real projectLeast: hasProject ? projectMinWidth : 0
    readonly property real experimentFloor: experimentOn ? experimentMinWidth : 0
    // Left once the fixed columns, the gaps, the parameters' least and every column's least are paid.
    readonly property real spare: Math.max(0, fixedRoom - whenWidth - whenMargin - nameLeast - sampleWidth
        - (pointsOn ? pointsWidth : 0) - durationWidth - columnGap * gapCount - parametersFloor - projectLeast
        - endingSingle - experimentFloor)
    // The name and the project share what lies above their least (each up to its widest, the name up to
    // `nameCap`; one that does not want its half leaves it to the other); then the ending and the
    // experiment share the rest, the parameters getting what remains.
    readonly property real nameMore: Math.max(0, Math.min(nameNeed, nameCap) - nameLeast)
    readonly property real projectMore: hasProject ? Math.max(0, projectWidth - projectMinWidth) : 0
    readonly property real nameExtra: Math.min(nameMore, Math.max(spare / 2, spare - projectMore))
    readonly property real nameColumn: Math.ceil(nameLeast + nameExtra)
    readonly property real projectExtra: Math.min(projectMore, Math.max(0, spare - nameExtra))
    readonly property real projectColumn: hasProject ? Math.ceil(projectMinWidth + projectExtra) : 0
    // What the ending and the experiment share (their least included).
    readonly property real room: spare - nameExtra - projectExtra + endingSingle + experimentFloor
    readonly property real endingColumn: Math.ceil(Math.max(endingSingle,
        Math.min(endingNeed, room * endingShare, room - experimentFloor)))
    readonly property real endingShare: 0.5
    readonly property real experimentColumn: !experimentOn ? 0
        : Math.ceil(Math.max(experimentFloor, Math.min(experimentNeed, room - endingColumn)))
    // The least width of the two columns that share the rest: the header sets them to its words.
    property int experimentMinWidth: 0
    property int parametersMinWidth: 0
    readonly property var wordsOf: [whenLong !== "" ? whenLong : when, experiment, showProject ? projectName : "", runName, sample, parameters, points, duration, endingText]
        .concat(tags.map(tag => tag.text)).filter(word => word !== "")

    implicitHeight: Math.max(Theme.controlHeightLarge, cell.implicitHeight + Theme.space2 * 2)
    implicitWidth: Theme.windowMinWidth - Theme.sidebarWidth - Theme.contentPadding * 2
    leftPadding: Theme.space4
    // The menu button lies over the right end of the row: the last column stops short of it.
    readonly property int menuRoom: hasMenu ? moreButton.width + Theme.space2 + Theme.space1 : 0
    rightPadding: Math.max(Theme.space4, menuRoom)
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
            objectName: "markBar"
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

    FontMetrics {
        id: nameMetrics

        font: nameLabel.font
    }
    FontMetrics {
        id: projectMetrics

        font: projectLabel.font
    }
    TextMetrics {
        id: nameFull

        font: nameLabel.font
        text: root.runName
    }

    contentItem: RowLayout {
        spacing: root.columnGap

        AppLabel {
            objectName: "when"
            text: root.when
            color: Theme.textSecondary
            font.features: Theme.tabularDigits
            Layout.preferredWidth: root.whenWidth
            Layout.maximumWidth: root.whenWidth
            Layout.rightMargin: root.whenMargin
            HoverHandler {
                id: whenHover
            }
            // the date in full, when the short way is shown.
            AppToolTip {
                objectName: "whenTip"
                text: root.whenLong
                visible: whenHover.hovered && root.whenCompact && root.whenLong !== ""
            }
        }
        Item {
            visible: root.experimentOn
            implicitHeight: experimentLabel.implicitHeight
            Layout.preferredWidth: root.experimentColumn
            Layout.maximumWidth: root.experimentColumn
            Layout.minimumWidth: 0
            Layout.alignment: Qt.AlignVCenter

            Icon {
                id: analysisMark

                objectName: "analysisMark"
                visible: root.analysis
                name: "chart-line"
                size: Theme.iconTiny
                color: Theme.textSecondary
                anchors.verticalCenter: parent.verticalCenter
            }
            AppLabel {
                id: experimentLabel

                objectName: "experiment"
                text: root.experiment
                anchors.left: root.analysis ? analysisMark.right : parent.left
                anchors.leftMargin: root.analysis ? Theme.space1 : 0
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
            }
        }
        AppLabel {
            id: projectLabel

            objectName: "project"
            visible: root.hasProject
            text: root.projectShown
            color: Theme.textSecondary
            elide: Text.ElideMiddle
            Layout.preferredWidth: root.projectColumn
            Layout.maximumWidth: root.projectColumn
        }
        AppLabel {
            id: nameLabel

            objectName: "runName"
            text: root.nameShown
            font.weight: Theme.weightBold
            elide: Text.ElideMiddle
            Layout.preferredWidth: root.nameColumn
            Layout.maximumWidth: root.nameColumn
        }
        AppLabel {
            id: sampleLabel
            objectName: "sample"
            text: root.sample
            color: Theme.textSecondary
            Layout.preferredWidth: root.sampleWidth
            Layout.maximumWidth: root.sampleWidth
        }
        Item {
            visible: !root.parametersOn
            Layout.fillWidth: true
            Layout.preferredWidth: 0
        }
        Text {
            id: parametersText
            visible: root.parametersOn
            objectName: "parameters"
            text: root.parameters
            elide: Text.ElideRight
            color: Theme.textSecondary
            font.family: Theme.fontFamily
            font.pixelSize: Theme.textDetail
            font.features: Theme.tabularDigits
            Layout.fillWidth: true
            Layout.preferredWidth: 0
            Layout.minimumWidth: root.parametersMinWidth
            HoverHandler {
                id: parametersHover
                objectName: "parametersHover"
            }
            // The whole of it, when the column cannot hold it.
            AppToolTip {
                id: parametersTip
                objectName: "parametersTip"
                text: root.parameters
                visible: parametersHover.hovered && parametersText.truncated
            }
        }
        AppLabel {
            id: pointsLabel
            objectName: "points"
            visible: root.pointsOn
            text: root.points
            horizontalAlignment: Text.AlignRight
            font.features: Theme.tabularDigits
            Layout.preferredWidth: root.pointsWidth
            Layout.maximumWidth: root.pointsWidth
        }
        AppLabel {
            id: durationLabel
            objectName: "duration"
            text: root.duration
            horizontalAlignment: Text.AlignRight
            color: Theme.textSecondary
            font.features: Theme.tabularDigits
            Layout.preferredWidth: root.durationWidth
            Layout.maximumWidth: root.durationWidth
        }
        Item {
            id: cell

            objectName: "ending"
            readonly property real need: tagsFlow.need
            readonly property real widest: tagsFlow.widest
            implicitHeight: Math.max(Theme.tagHeight, tagsFlow.implicitHeight)
            Layout.preferredWidth: root.endingColumn
            Layout.maximumWidth: root.endingColumn
            Layout.alignment: Qt.AlignVCenter

            // The tags in a line; those that do not fit wrap under (a tag is never cut).
            Ending {
                id: tagsFlow

                width: parent.width
                ending: root.ending
                endingText: root.endingText
                tags: root.tags
            }
        }
    }

    // The ending and the tags after it. `need` is their width in one line; a `probe` is one the screen
    // measures (not a row's own: no object name).
    component Ending: Flow {
        id: line

        property string ending
        property string endingText
        property var tags: []
        property bool probe: false
        readonly property real need: {
            let sum = 0
            let count = 0
            for (let i = 0; i < children.length; i++) {
                const child = children[i]
                if (child.visible && child.implicitWidth > 0) {
                    sum += child.implicitWidth
                    count++
                }
            }
            return sum + Math.max(0, count - 1) * spacing
        }

        // in a layout it asks for the width of its tags in one line
        Layout.preferredWidth: need
        readonly property real widest: {
            let widest = 0
            for (let i = 0; i < children.length; i++) {
                if (children[i].visible)
                    widest = Math.max(widest, children[i].implicitWidth)
            }
            return widest
        }

        spacing: Theme.space2

        Row {
            visible: line.ending === "done"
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
                text: line.endingText
                color: Theme.success
                font.family: Theme.fontFamily
                font.pixelSize: Theme.textBody
                font.weight: Theme.weightBold
            }
        }
        AppTag {
            objectName: line.probe ? "" : "endingTag"
            visible: line.ending !== "done" && line.ending !== ""
            text: line.endingText
            tone: line.ending === "stopped" || line.ending === "interrupted" ? "warning" : "danger"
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
