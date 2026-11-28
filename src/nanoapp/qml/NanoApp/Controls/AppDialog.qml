import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme

// A modal dialog in the middle of the window. What is declared inside goes between the title and the
// buttons; the buttons are given in `buttons`. Esc closes it; Tab stays inside; focus goes back to the
// item that had it.
Popup {
    id: root

    property string title
    default property alias content: contentColumn.data
    property alias buttons: buttonRow.data
    // The width the buttons need in one row.
    readonly property real buttonsWidth: {
        let total = 0
        const items = buttonRow.children
        for (let i = 0; i < items.length; i++)
            total += items[i].implicitWidth + (i > 0 ? buttonRow.spacing : 0)
        return total
    }
    // The item that gets focus when the dialog opens; the first one in Tab order if empty.
    property Item initialFocus
    property Item previousFocus

    parent: Overlay.overlay
    anchors.centerIn: parent
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape
    padding: Theme.space5
    // Wide enough for its buttons, never wider than the window less a margin.
    implicitWidth: Math.min(Math.max(Theme.space7 * Theme.space2, buttonsWidth + padding * 2),
                            parent ? parent.width - Theme.space6 * 2 : 0)
    implicitHeight: contentHeight + topPadding + bottomPadding

    onAboutToShow: previousFocus = root.parent ? root.parent.Window.activeFocusItem : null
    onOpened: {
        const first = initialFocus ? initialFocus : contentItem.nextItemInFocusChain(true)
        if (first)
            first.forceActiveFocus(Qt.TabFocusReason)
    }
    onClosed: {
        if (previousFocus)
            previousFocus.forceActiveFocus()
        previousFocus = null
    }

    enter: Transition {
        NumberAnimation {
            property: "opacity"
            from: 0
            to: 1
            duration: Theme.durationNormal
        }
    }
    exit: Transition {
        NumberAnimation {
            property: "opacity"
            from: 1
            to: 0
            duration: Theme.durationFast
        }
    }

    Overlay.modal: Rectangle {
        color: Theme.scrim
    }

    background: Rectangle {
        radius: Theme.radiusLargeFrame
        color: Theme.surfaceOverlay
        border.width: Theme.borderWidth
        border.color: Theme.dividerStrong

        AppShadow {
            radius: parent.radius
        }
    }

    contentItem: ColumnLayout {
        spacing: Theme.space4
        Accessible.role: Accessible.Dialog
        Accessible.name: root.title

        AppLabel {
            text: root.title
            role: "number"
            wrap: true
            Layout.fillWidth: true
            Layout.minimumWidth: 0
        }
        ColumnLayout {
            id: contentColumn

            spacing: Theme.space3
            Layout.fillWidth: true
            Layout.minimumWidth: 0
        }
        // The buttons sit at the right; when they do not fit in one row they wrap onto the next.
        Flow {
            id: buttonRow

            spacing: Theme.space2
            Layout.alignment: Qt.AlignRight
            Layout.preferredWidth: Math.min(root.buttonsWidth, root.availableWidth)
            Layout.minimumWidth: 0
            // A button wider than the row (a wide font) is squeezed to it; its text elides.
            onChildrenChanged: {
                for (let i = 0; i < children.length; i++) {
                    const button = children[i]
                    button.width = Qt.binding(() => Math.min(button.implicitWidth, buttonRow.width))
                }
            }
        }
    }
}
