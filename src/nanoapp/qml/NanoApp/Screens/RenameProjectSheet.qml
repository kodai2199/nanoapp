import QtQuick
import QtQuick.Layouts
import NanoApp.Controls
// Asks the new name of a project and goes; a refusal is said under the field, in words.
AppDialog {
    id: root
    objectName: "renameProjectDialog"
    // The project's path (its name, projects do not nest) and the name it shows now.
    property string path
    property string name
    property string error
    readonly property alias nameField: nameField
    signal submitted(string path, string name)
    title: qsTr("Rename project")
    initialFocus: nameField.field
    onAboutToShow: {
        nameField.text = root.name
        root.error = ""
    }
    onOpened: nameField.field.selectAll()
    AppTextField {
        id: nameField
        objectName: "renameProjectName"
        field.objectName: "renameProjectNameInput"
        field.maximumLength: 80
        label: qsTr("Name")
        errorText: root.error
        Layout.fillWidth: true
        onAccepted: root.submitted(root.path, text)
        onTextChanged: root.error = ""
    }
    buttons: [
        AppButton {
            objectName: "renameProjectCancel"
            text: qsTr("Cancel")
            onClicked: root.close()
        },
        AppButton {
            objectName: "renameProjectSave"
            text: qsTr("Rename")
            variant: "accent"
            onClicked: root.submitted(root.path, nameField.text)
        }
    ]
}
