import QtQuick
import QtQuick.Layouts
import NanoApp.Controls

// Asks for the name of a new user; the window creates it.
AppDialog {
    id: root
    objectName: "newUserDialog"

    property string error
    readonly property alias nameField: nameField
    signal submitted(string name)

    title: qsTr("New user")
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
        onAccepted: root.submitted(text)
        onTextChanged: root.error = ""
    }

    buttons: [
        AppButton {
            objectName: "newUserCancel"
            text: qsTr("Cancel")
            onClicked: root.close()
        },
        AppButton {
            objectName: "newUserCreate"
            text: qsTr("Create")
            variant: "accent"
            onClicked: root.submitted(nameField.text)
        }
    ]
}
