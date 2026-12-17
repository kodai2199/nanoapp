pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Bridge
import NanoApp.Theme
import NanoApp.Controls

// The analyses that read an open run, newest first, a few of them: a row each, opening its record. `analyses`:
// `{folder, title, name, when, outcome}`. Nothing shows when no analysis read the run.
AppCard {
    id: root

    title: qsTr("Analyses of this run")
    property var analyses: []
    // A `var` property reads undefined until its binding has run, and the order bindings run in is not fixed
    // (the Windows runner reads `analyses` first): `count` is an int, 0 until then, and the model guards.
    readonly property int count: root.analyses?.length ?? 0
    readonly property alias list: analysisList
    readonly property alias analysesMore: moreLabel
    readonly property int shown: 5
    signal openRequested(string folder)

    visible: root.count > 0

    Repeater {
        id: analysisList
        model: root.analyses?.slice(0, root.shown) ?? []

        // A row wraps when the card is narrow: the name keeps its room (it elides only when alone on its line
        // it is still too long) and the time and the chip go to the next line.
        Flow {
            id: row
            readonly property alias analysisOpen: nameButton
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
                id: outcomeTag
                visible: row.modelData.outcome !== "done"
                text: RunWords.outcomeText(row.modelData.outcome)
                tone: RunWords.outcomeTone(row.modelData.outcome)
            }
        }
    }
    AppLabel {
        id: moreLabel
        objectName: "analysesMore"
        visible: root.count > root.shown
        text: qsTr("and %1 more").arg(root.count - root.shown)
        role: "muted"
    }
}
