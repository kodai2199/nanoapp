pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts

// A dialog that asks yes or no. Focus starts on Cancel. Esc counts as cancelling.
// confirmEnabled: false disables the confirm button (no focus, no click, no key, no accelerator).
// alternateText: a third, quiet button between Cancel and Confirm; `alternate` is emitted and the
// dialog closes. The confirm button never gets narrower while the dialog is open: it keeps the widest
// confirmText seen since it opened, and at least confirmWidthText (the longest text a countdown takes,
// used only for measuring). When confirmEnabled turns false while Confirm has the focus, Cancel gets it.
AppDialog {
    id: root

    property string message
    property string confirmText
    property string confirmWidthText
    property string cancelText
    property string alternateText
    property bool confirmEnabled: true
    readonly property alias confirmButton: confirmButton
    readonly property alias alternateButton: alternateButton
    property bool danger: false
    signal confirmed
    signal cancelled
    signal alternate

    property bool decided: false
    // The widest confirm text seen since the dialog opened.
    property real widestSeen: 0

    function noteWidth(): void {
        widestSeen = Math.max(widestSeen, Math.ceil(current.advanceWidth))
    }

    initialFocus: cancelButton
    onAboutToShow: {
        decided = false
        widestSeen = Math.ceil(current.advanceWidth)
    }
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
                if (root.decided) // a double click: the dialog is fading out
                    return
                root.decided = true
                root.cancelled()
                root.close()
            }
        },
        AppButton {
            id: alternateButton
            objectName: "alternateButton"
            visible: root.alternateText !== ""
            text: root.alternateText
            variant: "quiet"
            onClicked: {
                if (root.decided)
                    return
                root.decided = true
                root.alternate()
                root.close()
            }
        },
        AppButton {
            id: confirmButton

            objectName: "confirmButton"
            text: root.confirmText
            variant: root.danger ? "danger" : "accent"
            enabled: root.confirmEnabled
            implicitWidth: Math.max(implicitContentWidth + leftPadding + rightPadding,
                                    Math.max(Math.ceil(widest.advanceWidth), root.widestSeen)
                                    + leftPadding + rightPadding,
                                    implicitHeight)
            // A button that gets disabled while it has the focus hands it to Cancel.
            onEnabledChanged: {
                if (!enabled && (activeFocus || focus))
                    cancelButton.forceActiveFocus(Qt.TabFocusReason)
            }
            onClicked: {
                if (root.decided || !root.confirmEnabled)
                    return
                root.decided = true
                root.confirmed()
                root.close()
            }

            TextMetrics {
                id: current

                font: confirmButton.font
                text: root.confirmText
                onAdvanceWidthChanged: root.noteWidth()
            }
            TextMetrics {
                id: widest

                font: confirmButton.font
                text: root.confirmWidthText
            }
        }
    ]
}
