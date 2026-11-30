import QtQuick
import QtQuick.Layouts
import NanoApp.Controls
import NanoApp.Bridge

// Asks for the name of a new group and where it goes: the top level or inside another group.
AppDialog {
    id: root
    objectName: "newGroupDialog"

    property string error
    // The group the new one goes in, "" for the top level.
    property string inside
    readonly property var places: [{ value: "", text: qsTr("Top level") }].concat(
        Projects.projects.map(group => ({ value: group.path, text: group.path.split("/").join(" / ") })))
    readonly property alias nameField: nameField
    signal submitted(string name, string inside)

    title: qsTr("New group")
    initialFocus: nameField.field
    onAboutToShow: {
        nameField.text = ""
        root.error = ""
        placeBox.currentValue = root.inside
    }

    AppTextField {
        id: nameField
        objectName: "newGroupName"
        field.objectName: "newGroupNameInput"
        field.maximumLength: 80
        label: qsTr("Name")
        placeholderText: qsTr("For example Transfer curves")
        errorText: root.error
        Layout.fillWidth: true
        onAccepted: root.submitted(text, root.inside)
        onTextChanged: root.error = ""
    }

    AppComboBox {
        id: placeBox
        objectName: "newGroupInside"
        field.objectName: "newGroupInsideInput"
        label: qsTr("Inside")
        model: root.places
        currentValue: root.inside
        onActivated: value => root.inside = value
        Layout.fillWidth: true
    }

    buttons: [
        AppButton {
            objectName: "newGroupCancel"
            text: qsTr("Cancel")
            onClicked: root.close()
        },
        AppButton {
            objectName: "newGroupCreate"
            text: qsTr("Create")
            variant: "accent"
            onClicked: root.submitted(nameField.text, root.inside)
        }
    ]
}
