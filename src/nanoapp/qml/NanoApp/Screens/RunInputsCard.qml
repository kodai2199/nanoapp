pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls

// The runs an analysis read, in place of the instruments of a run: a row each with its name, the day it was
// measured and, when it is no longer where it was, what became of it. `inputs`: `{name, state, folder, when}`
// with `state` "found", "trashed" or "not found"; a found one opens (`openRequested(folder)`), the others are
// shown muted.
Rectangle {
    id: root
    objectName: "runInputsCard"

    property string title: qsTr("Input runs")
    property var inputs: []
    signal openRequested(string folder)

    implicitHeight: column.implicitHeight + Theme.space4 * 2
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
        AppLabel {
            objectName: "noInputs"
            visible: root.inputs.length === 0
            text: qsTr("No input run is recorded")
            role: "muted"
            Layout.fillWidth: true
        }
        Repeater {
            model: root.inputs

            RowLayout {
                id: row
                required property var modelData
                readonly property bool found: modelData.state === "found"  // lint-ok: a code, not shown
                objectName: "inputRow"
                spacing: Theme.space2
                Layout.fillWidth: true
                Layout.minimumWidth: 0

                AppButton {
                    objectName: "inputOpen"
                    visible: row.found
                    text: row.modelData.name
                    variant: "quiet"
                    small: true
                    Layout.maximumWidth: parent.width * 0.6
                    onClicked: root.openRequested(row.modelData.folder)
                }
                AppLabel {
                    objectName: "inputName"
                    visible: !row.found
                    text: row.modelData.name
                    role: "muted"
                    elide: Text.ElideRight
                    Layout.maximumWidth: parent.width * 0.6
                }
                AppLabel {
                    objectName: "inputWhen"
                    visible: text !== ""
                    text: (row.modelData.when ?? "") !== "" ? RunWords.when(row.modelData.when) : ""
                    role: "muted"
                }
                Item {
                    Layout.fillWidth: true
                }
                AppTag {
                    objectName: "inputState"
                    visible: !row.found
                    text: row.modelData.state === "trashed" ? qsTr("In the trash") : qsTr("Not found")  // lint-ok: a code compared, not shown
                    tone: "neutral"
                }
            }
        }
    }
}
