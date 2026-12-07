pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls

// The analyses that read an open run, newest first, a few of them: a row each, opening its record. `analyses`:
// `{folder, title, name, when, ending}`. Nothing shows when no analysis read the run.
Rectangle {
    id: root
    objectName: "runAnalysesCard"

    property string title: qsTr("Analyses of this run")
    property var analyses: []
    readonly property int shown: 5
    signal openRequested(string folder)

    visible: root.analyses.length > 0
    implicitHeight: visible ? column.implicitHeight + Theme.space4 * 2 : 0
    implicitWidth: Theme.cardMinWidth
    radius: Theme.radiusLarge
    color: Theme.surfaceCard
    border.width: Theme.borderWidth
    border.color: Theme.divider
    Layout.fillWidth: true
    Layout.minimumWidth: 0
    Layout.alignment: Qt.AlignTop
    Accessible.role: Accessible.Grouping
    Accessible.name: title

    ColumnLayout {
        id: column
        x: Theme.space4
        y: Theme.space4
        width: parent.width - Theme.space4 * 2
        spacing: Theme.space2

        AppLabel {
            text: root.title
            role: "name"
            Layout.fillWidth: true
            Layout.minimumWidth: 0
        }
        Repeater {
            model: root.analyses.slice(0, root.shown)

            RowLayout {
                id: row
                required property var modelData
                objectName: "analysisRow"
                spacing: Theme.space2
                Layout.fillWidth: true
                Layout.minimumWidth: 0

                AppButton {
                    objectName: "analysisOpen"
                    text: (row.modelData.name ?? "") !== "" ? row.modelData.name : row.modelData.title
                    variant: "quiet"
                    small: true
                    Layout.maximumWidth: parent.width * 0.6
                    onClicked: root.openRequested(row.modelData.folder)
                }
                AppLabel {
                    objectName: "analysisWhen"
                    text: RunWords.when(row.modelData.when)
                    role: "muted"
                }
                Item {
                    Layout.fillWidth: true
                }
                AppTag {
                    objectName: "analysisEnding"
                    visible: row.modelData.ending !== "done"  // lint-ok: a code compared, not shown
                    text: RunWords.ending(row.modelData.ending)
                    tone: RunWords.endingTone(row.modelData.ending)
                }
            }
        }
        AppLabel {
            objectName: "analysesMore"
            visible: root.analyses.length > root.shown
            text: qsTr("and %1 more").arg(root.analyses.length - root.shown)
            role: "muted"
        }
    }
}
