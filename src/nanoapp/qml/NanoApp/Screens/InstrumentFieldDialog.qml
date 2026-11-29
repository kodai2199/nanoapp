import QtQuick
import QtQuick.Layouts
import NanoApp.Controls

// A small dialog with one field: the new name of an instrument, or its new address. The refusal shows under
// the field and the dialog stays; `submitted` carries the text.
AppDialog {
    id: root

    property string label
    property string value
    property string error
    property string confirmText
    readonly property alias field: input
    signal submitted(string text)

    initialFocus: input.field
    onAboutToShow: {
        input.text = root.value
        root.error = ""
    }
    onOpened: input.field.selectAll()

    AppTextField {
        id: input
        objectName: "instrumentFieldInput"
        field.objectName: "instrumentFieldText"
        field.maximumLength: 120
        label: root.label
        errorText: root.error
        Layout.fillWidth: true
        onAccepted: root.submitted(text)
        onTextChanged: root.error = ""
    }

    buttons: [
        AppButton {
            objectName: "instrumentFieldCancel"
            text: qsTr("Cancel")
            onClicked: root.close()
        },
        AppButton {
            objectName: "instrumentFieldOk"
            text: root.confirmText
            variant: "accent"
            onClicked: root.submitted(input.text)
        }
    ]
}
