import QtQuick
import QtQuick.Layouts
import NanoApp.Controls
import NanoApp.Bridge

// Asks for the name of a new project and where it goes: the top level or inside another project.
AppDialog {
    id: root
    objectName: "newProjectDialog"

    property string error
    // The project the new one goes in, "" for the top level.
    property string inside
    readonly property var places: [{ value: "", text: qsTr("Top level") }].concat(
        Projects.projects.map(project => ({ value: project.path, text: project.path.split("/").join(" / ") })))
    readonly property alias nameField: nameField
    signal submitted(string name, string inside)

    title: qsTr("New project")
    initialFocus: nameField.field
    onAboutToShow: {
        nameField.text = ""
        root.error = ""
        placeBox.currentValue = root.inside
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
        onAccepted: root.submitted(text, root.inside)
        onTextChanged: root.error = ""
    }

    AppComboBox {
        id: placeBox
        objectName: "newProjectInside"
        field.objectName: "newProjectInsideInput"
        label: qsTr("Inside")
        model: root.places
        currentValue: root.inside
        onActivated: value => root.inside = value
        Layout.fillWidth: true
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
            onClicked: root.submitted(nameField.text, root.inside)
        }
    ]
}
