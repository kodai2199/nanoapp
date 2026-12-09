import QtQuick
import QtQuick.Layouts
import NanoApp.Controls
// Asks the new name of a project and goes; a refusal is said under the field, in words.
AppFormDialog {
    id: root
    objectName: "renameProjectDialog"
    // The project's path (its name, projects do not nest) and the name it shows now.
    property string path
    property string name
    readonly property alias nameField: nameField
    readonly property string newName: nameField.text
    title: qsTr("Rename project")
    cancelText: qsTr("Cancel")
    cancelName: "renameProjectCancel"
    submitText: qsTr("Rename")
    submitName: "renameProjectSave"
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
        onTextChanged: root.error = ""
    }
}
