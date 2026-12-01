pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme

// Numbered steps: `{title, text, state}` state "done", "current" or "todo". The current one is ringed.
// With `live`, the current step is itself a button (hover, focus, Enter, click) that shows `keys`;
// so is any other step whose `enabled` is true (a done step, or one that can be done early), and
// Tab walks them in order, between `backtabTarget` and `tabTarget`.
ColumnLayout {
    id: root

    property var steps: []
    // The current step does what the screen's main button does.
    property bool live: false
    property var keys: []
    // Where Tab and Shift+Tab go from the live step.
    property Item tabTarget
    property Item backtabTarget
    readonly property Item liveItem: repeater.liveStep
    // The first and last step that is a button, for the Tab order around the list.
    property Item firstItem
    property Item lastItem

    // The current step's button was used, or any step's (`index`).
    signal activated
    signal stepActivated(int index)

    function refresh() {
        let first = null
        let last = null
        for (let i = 0; i < repeater.count; ++i) {
            const item = repeater.itemAt(i) as StepButton
            if (item && item.isButton) {
                first = first ?? item
                last = item
            }
        }
        root.firstItem = first
        root.lastItem = last
    }

    // Focus the next (or previous) step that is a button; else leave for the target.
    function move(index, direction) {
        const reason = direction > 0 ? Qt.TabFocusReason : Qt.BacktabFocusReason
        for (let i = index + direction; i >= 0 && i < repeater.count; i += direction) {
            const item = repeater.itemAt(i) as StepButton
            if (item && item.isButton) {
                item.forceActiveFocus(reason)
                return true
            }
        }
        const target = direction > 0 ? root.tabTarget : root.backtabTarget
        if (!target)
            return false
        target.forceActiveFocus(reason)
        return true
    }

    spacing: Theme.space3
    Accessible.role: Accessible.List
    Accessible.name: steps.length > 0 ? steps[0].title : ""

    Repeater {
        id: repeater

        // The delegate of the current step, when `live`.
        property Item liveStep

        model: root.steps
        onItemAdded: root.refresh()
        onItemRemoved: Qt.callLater(root.refresh)

        delegate: StepButton {}
    }

    component StepButton: AbstractButton {
        id: step

        required property int index
        required property var modelData
        readonly property string stepState: modelData.state ?? ""
        readonly property bool current: stepState === "current"
        readonly property bool isLive: root.live && current
        readonly property bool isButton: root.live && (modelData.enabled ?? current)

        Layout.fillWidth: true
        implicitHeight: row.implicitHeight + topPadding + bottomPadding
        padding: Theme.space3
        hoverEnabled: isButton
        enabled: isButton
        focusPolicy: isButton ? Qt.StrongFocus : Qt.NoFocus
        Accessible.role: isButton ? Accessible.Button : Accessible.ListItem
        Accessible.name: modelData.title
        Accessible.description: modelData.text ?? ""
        Accessible.onPressAction: if (isButton) clicked()
        Keys.onReturnPressed: if (isButton) clicked()
        Keys.onEnterPressed: if (isButton) clicked()
        Keys.onTabPressed: event => { event.accepted = root.move(index, 1) }
        Keys.onBacktabPressed: event => { event.accepted = root.move(index, -1) }
        onClicked: {
            root.stepActivated(index)
            if (current)
                root.activated()
        }
        onIsButtonChanged: root.refresh()
        onIsLiveChanged: {
            if (isLive)
                repeater.liveStep = step
            else if (repeater.liveStep === step)
                repeater.liveStep = null
        }
        Component.onCompleted: if (isLive) repeater.liveStep = step

        background: Rectangle {
            radius: Theme.radiusLarge
            color: !step.isButton ? Theme.clear
                : step.down ? Theme.surfacePressed
                : step.hovered ? Theme.surfaceHover
                : step.isLive ? Theme.accentSoft : Theme.clear
            border.width: step.isLive ? Theme.borderWidth : 0
            border.color: Theme.accent

            FocusRing {
                visible: step.visualFocus
                controlRadius: Theme.radiusLarge
            }
        }

        contentItem: RowLayout {
            id: row

            spacing: Theme.space3

            Rectangle {
                implicitWidth: Theme.space5
                implicitHeight: Theme.space5
                radius: Theme.radiusFull
                color: step.stepState === "done" ? Theme.accent
                    : step.current ? Theme.accentSoft : Theme.surfaceSunken
                border.width: step.stepState !== "done" && !step.current ? Theme.borderWidth : Theme.focusWidth
                border.color: step.stepState !== "done" && !step.current ? Theme.divider : Theme.accent
                Layout.alignment: Qt.AlignTop

                Icon {
                    objectName: "stepTick"
                    visible: step.stepState === "done"
                    anchors.centerIn: parent
                    name: "check"
                    size: Theme.iconSmall
                    color: Theme.accentContrast
                }
                AppLabel {
                    visible: step.stepState !== "done"
                    anchors.centerIn: parent
                    text: String(step.index + 1)
                    role: "detail"
                    font.weight: Theme.weightBold
                    color: step.current ? Theme.accentText : Theme.textMuted
                }
            }
            ColumnLayout {
                spacing: 0
                Layout.fillWidth: true
                Layout.minimumWidth: 0

                AppLabel {
                    text: step.modelData.title
                    role: "name"
                    color: step.stepState !== "done" && !step.current ? Theme.textSecondary : Theme.text
                    Layout.fillWidth: true
                }
                AppLabel {
                    visible: (step.modelData.text ?? "") !== ""
                    text: step.modelData.text ?? ""
                    color: Theme.textMuted
                    wrap: true
                    Layout.fillWidth: true
                }
            }
            AppKeys {
                objectName: "stepKeys"
                visible: step.isLive
                keys: root.keys
                Layout.alignment: Qt.AlignVCenter
            }
        }
    }
}
