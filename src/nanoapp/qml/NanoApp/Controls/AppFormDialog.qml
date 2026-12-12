import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// A dialog that asks for something: fields in the middle, Cancel and a submit button below.
// `ready` says the fields are good: only then Enter, or the button, sends `submitted`. `error` is a
// refusal in words; it shows in its own line when `errorName` (its objectName) is set, else the
// fields show it themselves. Esc cancels; the first field gets focus (`initialFocus` otherwise).
// The caller closes the dialog when it is done, or leaves it open to show a refusal.
AppDialog {
    id: root

    property bool ready: true
    property string error
    // objectName of the error line; empty: no line, the fields show `error` themselves.
    property string errorName
    readonly property alias errorLabel: errorLabel
    readonly property alias cancelButton: cancelButton
    readonly property alias submitButton: submitButton
    property string cancelText
    property string cancelName
    property string submitText
    property string submitName
    // Fields and what goes with them.
    default property alias fields: fieldColumn.data

    signal submitted

    function submit(): void {
        if (root.opened && root.ready)
            root.submitted()
    }

    content: [
        ColumnLayout {
            id: fieldColumn
            spacing: Theme.space3
            Layout.fillWidth: true
            // Enter in any field; the buttons take their own.
            Keys.onReturnPressed: root.submit()
            Keys.onEnterPressed: root.submit()
        },
        AppLabel {
            id: errorLabel
            objectName: root.errorName
            visible: root.errorName !== "" && root.error !== ""
            text: root.error
            role: "detail"
            color: Theme.danger
            wrap: true
            Layout.fillWidth: true
            Layout.minimumWidth: 0
        }
    ]

    buttons: [
        AppButton {
            id: cancelButton
            objectName: root.cancelName
            text: root.cancelText
            onClicked: root.close()
        },
        AppButton {
            id: submitButton
            objectName: root.submitName
            text: root.submitText
            variant: "accent"
            enabled: root.ready
            onClicked: root.submit()
        }
    ]
}
