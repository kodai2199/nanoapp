import QtQuick
import QtQuick.Layouts

// A dialog that asks yes or no. Focus starts on Cancel. Esc counts as cancelling.
AppDialog {
    id: root

    property string message
    property string confirmText
    property string cancelText
    property bool danger: false
    signal confirmed
    signal cancelled

    property bool decided: false

    initialFocus: cancelButton
    onAboutToShow: decided = false
    onClosed: {
        if (!decided)
            cancelled()
        decided = true
    }

    AppLabel {
        text: root.message
        wrap: true
        Layout.fillWidth: true
    }

    buttons: [
        AppButton {
            id: cancelButton

            text: root.cancelText
            onClicked: {
                root.decided = true
                root.cancelled()
                root.close()
            }
        },
        AppButton {
            text: root.confirmText
            variant: root.danger ? "danger" : "accent"
            onClicked: {
                root.decided = true
                root.confirmed()
                root.close()
            }
        }
    ]
}
