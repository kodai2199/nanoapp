import QtQuick
import QtQuick.Layouts
import NanoApp.Controls

// Confirm limits: hands the instruments every limit typed in `fields`. Leaving a field or Enter
// confirms it too; the button says so to the mouse. It takes no focus, so the field keeps it
// and the text is sent once, by the click.
AppButton {
    id: root

    required property InstrumentsLimitFields fields
    property bool locked: false

    objectName: "confirmLimits"
    focusPolicy: Qt.NoFocus
    visible: root.fields.pending
    enabled: !root.locked
    text: qsTr("Confirm limits")
    variant: "accent"
    small: true
    Layout.fillWidth: false
    onClicked: root.fields.send()
}
