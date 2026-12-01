import QtQuick
import QtQuick.Layouts
import NanoApp.Controls

// Asks for the name of a new project and goes.
AppDialog {
    id: root
    objectName: "newProjectDialog"

    property string error

    readonly property alias nameField: nameField

    signal submitted(string name)

    title: qsTr("New project")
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
        onAccepted: root.submitted(text)
        onTextChanged: root.error = ""
    }

    buttons: [
        AppButton {
            objectName: "newProjectCancel"
            text: qsTr("Cancel")
            onClicked: root.close()
        },
        AppButton {
            objectName: "newProjectCreate"
            text: qsTr("Create")
            variant: "accent"
            onClicked: root.submitted(nameField.text)
        }
    ]
}
