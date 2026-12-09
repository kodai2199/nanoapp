import QtQuick
import QtQuick.Layouts
import NanoApp.Controls

// A small dialog with one field: the new name of an instrument, or its new address. The refusal shows under
// the field and the dialog stays; `text` holds what was typed when `submitted` comes.
AppFormDialog {
    id: root

    property string label
    property string value
    readonly property alias field: input
    readonly property string text: input.text

    cancelText: qsTr("Cancel")
    cancelName: "instrumentFieldCancel"
    submitName: "instrumentFieldOk"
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
        onTextChanged: root.error = ""
    }
}
