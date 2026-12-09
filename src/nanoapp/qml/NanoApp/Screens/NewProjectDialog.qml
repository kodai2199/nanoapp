import QtQuick
import QtQuick.Layouts
import NanoApp.Controls

// Asks for the name of a new project and goes.
AppFormDialog {
    id: root
    objectName: "newProjectDialog"


    readonly property alias nameField: nameField
    readonly property string name: nameField.text

    title: qsTr("New project")
    cancelText: qsTr("Cancel")
    cancelName: "newProjectCancel"
    submitText: qsTr("Create")
    submitName: "newProjectCreate"
    initialFocus: nameField.field
    onAboutToShow: {
        nameField.text = ""
        root.error = ""
    }

    AppTextField {
        id: nameField
        objectName: "newProjectName"
        field.objectName: "newProjectNameInput"
        field.maximumLength: 80
        label: qsTr("Name")
        placeholderText: qsTr("For example Transfer curves")
        errorText: root.error
        Layout.fillWidth: true
        onTextChanged: root.error = ""
    }
}
