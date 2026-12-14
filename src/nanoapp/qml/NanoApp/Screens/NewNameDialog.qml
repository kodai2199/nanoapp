import QtQuick
import QtQuick.Layouts
import NanoApp.Controls

// Asks the name of a new user or project and goes. `stem` ("newUser", "newProject") names the parts.
AppFormDialog {
    id: root

    required property string stem
    property alias placeholder: nameField.placeholderText
    readonly property alias nameField: nameField
    readonly property string name: nameField.text

    objectName: root.stem + "Dialog"
    cancelText: qsTr("Cancel")
    cancelName: root.stem + "Cancel"
    submitText: qsTr("Create")
    submitName: root.stem + "Create"
    initialFocus: nameField.field
    onAboutToShow: {
        nameField.text = ""
        root.error = ""
    }

    AppTextField {
        id: nameField
        field.objectName: root.stem + "NameInput"
        field.maximumLength: 80
        label: qsTr("Name")
        errorText: root.error
        Layout.fillWidth: true
        onTextChanged: root.error = ""
    }
}
