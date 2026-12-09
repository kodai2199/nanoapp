import QtQuick
import QtQuick.Layouts
import NanoApp.Controls

// Asks for the name of a new user; the window creates it.
AppFormDialog {
    id: root
    objectName: "newUserDialog"

    readonly property alias nameField: nameField
    readonly property string name: nameField.text

    title: qsTr("New user")
    cancelText: qsTr("Cancel")
    cancelName: "newUserCancel"
    submitText: qsTr("Create")
    submitName: "newUserCreate"
    initialFocus: nameField.field
    onAboutToShow: {
        nameField.text = ""
        root.error = ""
    }

    AppTextField {
        id: nameField
        objectName: "newUserName"
        field.objectName: "newUserNameInput"
        field.maximumLength: 80
        label: qsTr("Name")
        placeholderText: qsTr("For example Anna Rossi")
        errorText: root.error
        Layout.fillWidth: true
        onTextChanged: root.error = ""
    }
}
