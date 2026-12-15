import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The runs-queue chip of the title line, while a queue exists: "Runs queue · 2 of 5 · 3 waiting ▾". A click, Enter or
// Space opens the list of the queue (Esc closes it). Amber while the queue holds.
Control {
    id: root
    objectName: "queueChip"

    readonly property alias label: label
    readonly property string text: QueueWords.line(false)

    visible: QueueWords.exists
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    implicitHeight: Theme.tagHeight + Theme.space1
    implicitWidth: row.implicitWidth + Theme.space3 + Theme.space3
    // It gives way to the title before it is cut; what is cut is said by the tooltip.
    Layout.minimumWidth: Math.min(implicitWidth, Theme.queueChipMinWidth)
    Accessible.role: Accessible.Button
    Accessible.name: text
    Accessible.focusable: true

    function open(): void {
        Navigator.open("queue", {})  // lint-ok: a name or a code, not shown
    }

    Keys.onReturnPressed: root.open()
    Keys.onEnterPressed: root.open()
    Keys.onSpacePressed: root.open()

    background: Rectangle {
        radius: Theme.radiusFull
        color: QueueWords.held ? Theme.warningSurface : tap.pressed ? Theme.accentRing : root.hovered ? Theme.accentSoft : Theme.surfaceCard
        border.width: Theme.borderWidth
        border.color: QueueWords.held ? Theme.warningLine : Theme.accentRing

        SelectionRing {
            visible: root.visualFocus
        }
    }
    contentItem: RowLayout {
        id: row
        spacing: Theme.space1

        // The whole line's width: the chip asks for it, and shows the shorter line (no "waiting") where it is not given.
        TextMetrics {
            id: whole

            font: label.font
            text: root.text
        }
        AppLabel {
            id: label
            readonly property bool compact: width < Math.ceil(whole.advanceWidth)
            text: compact ? QueueWords.dock(false) : root.text
            role: "detail"
            font.weight: Theme.weightBold
            color: QueueWords.held ? Theme.warning : Theme.accentText
            Layout.fillWidth: true
            Layout.preferredWidth: Math.ceil(whole.advanceWidth)
            Layout.alignment: Qt.AlignVCenter
        }
        Icon {
            name: "chevron-down"
            size: Theme.iconTiny
            color: QueueWords.held ? Theme.warning : Theme.accentText
            Layout.alignment: Qt.AlignVCenter
        }
    }
    HoverHandler {
        id: hover
    }
    TapHandler {
        id: tap
        onTapped: root.open()
    }
    AppToolTip {
        text: root.text
        visible: hover.hovered && (label.truncated || label.compact)
    }
}
