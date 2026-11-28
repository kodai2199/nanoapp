pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme

// Numbered steps: `{title, text, state}` state "done", "current" or "todo". The current one is ringed.
// With `live`, the current step is itself a button (hover, focus, Enter, click) that shows `keys`.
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

    signal activated

    spacing: Theme.space3
    Accessible.role: Accessible.List
    Accessible.name: steps.length > 0 ? steps[0].title : ""

    Repeater {
        id: repeater

        // The delegate of the current step, when `live`.
        property Item liveStep

        model: root.steps

        AbstractButton {
            id: step

            required property int index
            required property var modelData
            readonly property string stepState: modelData.state ?? ""
            readonly property bool current: stepState === "current"
            readonly property bool isLive: root.live && current

            Layout.fillWidth: true
            implicitHeight: row.implicitHeight + topPadding + bottomPadding
            padding: Theme.space3
            hoverEnabled: isLive
            enabled: isLive
            focusPolicy: isLive ? Qt.StrongFocus : Qt.NoFocus
            KeyNavigation.tab: root.tabTarget
            KeyNavigation.backtab: root.backtabTarget
            Accessible.role: isLive ? Accessible.Button : Accessible.ListItem
            Accessible.name: modelData.title
            Accessible.description: modelData.text ?? ""
            Accessible.onPressAction: if (isLive) clicked()
            Keys.onReturnPressed: if (isLive) clicked()
            Keys.onEnterPressed: if (isLive) clicked()
            onClicked: root.activated()
            onIsLiveChanged: {
                if (isLive)
                    repeater.liveStep = step
                else if (repeater.liveStep === step)
                    repeater.liveStep = null
            }
            Component.onCompleted: if (isLive) repeater.liveStep = step

            background: Rectangle {
                radius: Theme.radiusLarge
                color: !step.isLive ? Theme.clear
                    : step.down ? Theme.surfacePressed
                    : step.hovered ? Theme.surfaceHover : Theme.accentSoft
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
}
