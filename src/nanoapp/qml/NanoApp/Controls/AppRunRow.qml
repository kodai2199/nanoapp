import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// One row of the Runs list: when, experiment, name, sample, the parameters (tabular digits), points, duration and
// how it ended. The words are the caller's. `ending` is "done", "stopped", "failed", "interrupted" or "notsafe"
// (`endingText` its word); `tags` are `{text, tone}` more tags after it ("Simulated", "No limits"). The
// fixed columns keep their width, so rows line up with a header; the experiment and the parameters share the
// rest and elide, the tags never do: the ending column is as wide as its tags need (up to a share of the row)
// and a tag that does not fit beside the others wraps under them, the row growing. A number is never cut:
// the duration column is as wide as its longest. In a narrow row the name keeps a useful part of its width
// (cut in the middle, so that names with the same beginning stay apart) while the parameters, then the
// points, then the experiment give way.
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
    property var tags: []

    // Widths of the fixed columns: a header uses the same.
    readonly property int whenWidth: 128
    readonly property int projectBase: 52
    // What the project column wants (its widest name) and the least it keeps (the header word).
    property int projectWidth: projectBase
    property int projectMinWidth: projectBase
    // In the selection of several runs: marked by a bar as well as by the colour.
    property bool marked: false
    // The name column: at least the header word (`nameMinWidth`) and, of the widest name (`nameNeed`, up to
    // `nameCap`), what `nameFloor` allows; it grows to the name before the experiment does.
    readonly property int nameBase: 40
    readonly property real nameFloor: Theme.space7 * 2
    readonly property real nameCap: Theme.space7 * 5
    property int nameMinWidth: nameBase
    property real nameNeed: nameLabel.implicitWidth
    readonly property real nameLeast: Math.max(nameMinWidth, Math.min(nameNeed, nameFloor))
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
    // In the list of all projects the Parameters column goes first when the others, at their least, do not fit:
    // the screen reads `parametersFit` of its probe row and tells every row (`parametersOn`).
    property bool parametersOn: true
    readonly property bool parametersFit: fixedRoom - widthsLeastAll - parametersMinWidth - Theme.space2 * gapCountAll >= 0
    readonly property bool pointsFit: fixedRoom - widthsLeastAll - Theme.space2 * gapCountAll >= 0
    // What the columns that never give way ask for, the gaps (the Parameters spot counts, filled or not) and
    // what the row has to give.
    readonly property int gapCountAll: showProject ? 8 : 7
    readonly property int gapCount: gapCountAll - (pointsOn ? 0 : 1)
    readonly property real widthsLeastAll: whenWidth + nameLeast + sampleWidth + pointsWidth + durationWidth + endingSingle
        + experimentMinWidth + projectLeast
    readonly property real widthsLeast: widthsLeastAll - (pointsOn ? 0 : pointsWidth)
    readonly property real fixedRoom: width - leftPadding - rightPadding
    readonly property real projectLeast: showProject ? projectMinWidth : 0
    // Short of room even with the gaps closed up and without Parameters (the smallest window, a long tag):
    // Experiment and Project give up part of their header word, in proportion, so the ending is never pushed
    // under the menu button.
    readonly property real shortage: Math.max(0, widthsLeast + (parametersOn ? parametersMinWidth : 0)
        + columnGap * gapCount - fixedRoom)
    readonly property real squeezeLeast: Theme.space7
    readonly property real experimentFloor: shortage > 0 ? Math.floor(Math.max(Math.min(experimentMinWidth, squeezeLeast),
        experimentMinWidth - shortage * experimentMinWidth / (experimentMinWidth + projectLeast))) : experimentMinWidth
    readonly property real projectFloor: shortage > 0 && showProject ? Math.floor(Math.max(Math.min(projectMinWidth, squeezeLeast),
        projectMinWidth - shortage * projectMinWidth / (experimentMinWidth + projectLeast))) : projectLeast
    // The project column takes the header word, and of what is left beyond the least of every other column,
    // a share of it up to what it wants: so it never pushes a column out of the row.
    readonly property real projectSlack: Math.max(0, fixedRoom - widthsLeast - (parametersOn ? parametersMinWidth : 0)
        - columnGap * gapCount)
    readonly property real projectColumn: showProject ? Math.ceil(Math.min(Math.max(projectWidth, projectFloor), projectFloor + projectSlack * 0.4)) : 0
    // What is left for the two once the fixed columns, the gaps and the parameters' least are paid.
    readonly property real room: Math.max(0, width - leftPadding - rightPadding - whenWidth - nameLeast - sampleWidth
        - (pointsOn ? pointsWidth : 0) - durationWidth - columnGap * gapCount - parametersFloor
        - projectColumn)
    // The ending takes what its tags need up to a share of that room (the rest wraps under); the
    // experiment takes its name in full up to what is left, so it is the last to elide, after the
    // parameters (which only get the rest) and the sample (a narrow column of its own).
    // The name takes its width first (what is left of the room once the ending and the experiment have their
    // least), then the ending and the experiment share the rest.
    readonly property real nameExtra: Math.max(0, Math.min(Math.min(nameNeed, nameCap) - nameLeast, room - endingSingle - experimentFloor))
    readonly property real nameColumn: Math.ceil(nameLeast + nameExtra)
    readonly property real endingColumn: Math.ceil(Math.max(endingSingle, Math.min(endingNeed, (room - nameExtra) * endingShare)))
    readonly property real endingShare: 0.5
    readonly property real experimentColumn: Math.ceil(Math.max(experimentFloor, Math.min(experimentNeed, room - nameExtra - endingColumn)))
    // Least width of the two columns that share the rest: the header sets them to its words.
    property int experimentMinWidth: 0
    property int parametersMinWidth: 0
    readonly property var wordsOf: [when, experiment, showProject ? projectName : "", runName, sample, parameters, points, duration, endingText]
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

    contentItem: RowLayout {
        spacing: root.columnGap

        AppLabel {
            objectName: "when"
            text: root.when
            color: Theme.textSecondary
            font.features: Theme.tabularDigits
            Layout.preferredWidth: root.whenWidth
            Layout.maximumWidth: root.whenWidth
        }
        Item {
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
            objectName: "project"
            visible: root.showProject
            text: root.projectName
            color: Theme.textSecondary
            Layout.preferredWidth: root.projectColumn
            Layout.maximumWidth: root.projectColumn
        }
        AppLabel {
            id: nameLabel

            objectName: "runName"
            text: root.runName
            font.weight: Theme.weightBold
            elide: Text.ElideMiddle
            Layout.preferredWidth: root.nameColumn
            Layout.maximumWidth: root.nameColumn
        }
        AppLabel {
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
                objectName: "parametersTip"
                text: root.parameters
                visible: parametersHover.hovered && parametersText.truncated
            }
        }
        AppLabel {
            objectName: "points"
            visible: root.pointsOn
            text: root.points
            horizontalAlignment: Text.AlignRight
            font.features: Theme.tabularDigits
            Layout.preferredWidth: root.pointsWidth
            Layout.maximumWidth: root.pointsWidth
        }
        AppLabel {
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
