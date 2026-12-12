pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Bridge
import NanoApp.Theme
import NanoApp.Controls

// The analyses that read an open run, newest first, a few of them: a row each, opening its record. `analyses`:
// `{folder, title, name, when, ending}`. Nothing shows when no analysis read the run.
AppCard {
    id: root

    title: qsTr("Analyses of this run")
    property var analyses: []
    readonly property alias list: analysisList
    readonly property alias analysesMore: moreLabel
    readonly property int shown: 5
    signal openRequested(string folder)

    visible: root.analyses.length > 0

    Repeater {
        id: analysisList
        model: root.analyses.slice(0, root.shown)

        // A row wraps when the card is narrow: the name keeps its room (it elides only when alone on its line
        // it is still too long) and the time and the chip go to the next line.
        Flow {
            id: row
            readonly property alias analysisOpen: nameButton
            readonly property alias analysisWhen: whenLabel
            readonly property alias analysisEnding: endingTag
            required property var modelData
            spacing: Theme.space2
            Layout.fillWidth: true
            Layout.minimumWidth: 0

            AppButton {
                id: nameButton
                objectName: "analysisOpen"
                text: (row.modelData.name ?? "") !== "" ? row.modelData.name : row.modelData.title
                variant: "quiet"
                elide: Text.ElideMiddle
                small: true
                width: Math.min(implicitWidth, row.width)
                onClicked: root.openRequested(row.modelData.folder)
            }
            AppLabel {
                id: whenLabel
                text: Format.when(row.modelData.when, Language.language)
                role: "muted"
                height: nameButton.height
                verticalAlignment: Text.AlignVCenter
            }
            AppTag {
                id: endingTag
                visible: row.modelData.ending !== "done"
                text: RunWords.ending(row.modelData.ending)
                tone: RunWords.endingTone(row.modelData.ending)
            }
        }
    }
    AppLabel {
        id: moreLabel
        objectName: "analysesMore"
        visible: root.analyses.length > root.shown
        text: qsTr("and %1 more").arg(root.analyses.length - root.shown)
        role: "muted"
    }
}
