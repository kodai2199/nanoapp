pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Bridge
import NanoApp.Theme
import NanoApp.Controls

// The runs an analysis read, in place of the instruments of a run: a row each with its name, the day it was
// measured and, when it is no longer where it was, what became of it. `inputs`: `{name, state, folder, when}`
// with `state` "found", "trashed" or "not found"; a found one opens (`openRequested(folder)`), the others are
// shown muted.
AppCard {
    id: root

    title: qsTr("Input runs")
    property var inputs: []
    readonly property alias list: inputList
    signal openRequested(string folder)


    AppLabel {
        objectName: "noInputs"
        visible: root.inputs.length === 0
        text: qsTr("No input run is recorded")
        role: "muted"
        Layout.fillWidth: true
    }
    Repeater {
        id: inputList
        model: root.inputs

        RowLayout {
            id: row
            readonly property alias inputOpen: openButton
            readonly property alias inputName: nameLabel
            readonly property alias inputWhen: whenLabel
            readonly property alias inputState: stateTag
            required property var modelData
            readonly property bool found: modelData.state === "found"
            spacing: Theme.space2
            Layout.fillWidth: true
            Layout.minimumWidth: 0

            AppButton {
                id: openButton
                objectName: "inputOpen"
                visible: row.found
                text: row.modelData.name
                variant: "quiet"
                small: true
                Layout.maximumWidth: parent.width * 0.6
                onClicked: root.openRequested(row.modelData.folder)
            }
            AppLabel {
                id: nameLabel
                objectName: "inputName"
                visible: !row.found
                text: row.modelData.name
                role: "muted"
                elide: Text.ElideRight
                Layout.maximumWidth: parent.width * 0.6
            }
            AppLabel {
                id: whenLabel
                objectName: "inputWhen"
                visible: text !== ""
                text: (row.modelData.when ?? "") !== "" ? Format.when(row.modelData.when, Language.language) : ""
                role: "muted"
            }
            Item {
                Layout.fillWidth: true
            }
            AppTag {
                id: stateTag
                objectName: "inputState"
                visible: !row.found
                text: row.modelData.state === "trashed" ? qsTr("In the trash") : qsTr("Not found")
                tone: "neutral"
            }
        }
    }
}
