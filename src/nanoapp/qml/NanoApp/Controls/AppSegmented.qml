pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme

// A row of mutually exclusive choices. `model`: `{value, text, iconName, keys}` (with an icon the text is the
// accessible name and the tooltip; `keys` are key caps drawn after the text). One Tab stop; Left and Right choose the neighbour.
Control {
    id: root

    property var model: []
    property var currentValue
    // The accessible name of the whole row.
    property string label
    // one choice under the other, when the row does not fit
    property bool stacked: false
    signal activated(var value)

    readonly property int currentIndex: {
        for (let i = 0; i < model.length; i++) {
            if (model[i].value === currentValue)
                return i
        }
        return -1
    }

    function choose(index: int): void {
        if (index >= 0 && index < model.length && index !== currentIndex)
            activated(model[index].value)
    }

    implicitHeight: stacked ? model.length * Theme.segmentedHeight + padding * 2 : Theme.segmentedHeight
    implicitWidth: model.length * Theme.controlHeight * 2
    padding: Theme.focusWidth
    focusPolicy: Qt.StrongFocus
    Accessible.role: Accessible.Grouping
    Accessible.name: label
    Accessible.description: currentIndex >= 0 ? model[currentIndex].text : ""

    Keys.onLeftPressed: choose(currentIndex < 0 ? 0 : currentIndex - 1)
    Keys.onRightPressed: choose(currentIndex + 1)

    background: Rectangle {
        radius: Theme.radiusMedium
        color: Theme.surfaceSunken
        border.width: Theme.borderWidth
        border.color: Theme.divider

        FocusRing {
            visible: root.visualFocus
            controlRadius: Theme.radiusMedium
        }
    }

    contentItem: GridLayout {
        columns: root.stacked ? 1 : Math.max(1, root.model.length)
        columnSpacing: 0
        rowSpacing: 0

        Repeater {
            model: root.model

            Item {
                id: segment

                required property int index
                required property var modelData
                readonly property bool on: root.currentIndex === index
                readonly property string icon: modelData.iconName ?? ""

                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.preferredWidth: 1
                Layout.minimumWidth: 0
                Accessible.role: Accessible.RadioButton
                Accessible.name: modelData.text
                Accessible.checked: on
            Accessible.checkable: true
            Accessible.focusable: true
            Accessible.onPressAction: root.choose(segment.index)

                Rectangle {
                    anchors.fill: parent
                    radius: Theme.radiusMedium
                    color: segment.on ? Theme.segmentThumb : area.containsMouse ? Theme.surfaceHover : Theme.clear
                    border.width: segment.on && Theme.dark ? Theme.borderWidth : 0
                    border.color: Theme.dividerStrong
                }
                Icon {
                    visible: (segment.modelData.iconName ?? "") !== ""
                    anchors.centerIn: parent
                    name: segment.icon
                    size: Theme.iconSmall
                    color: segment.on ? Theme.text : Theme.textMuted
                }
                Row {
                    visible: (segment.modelData.iconName ?? "") === ""
                    anchors.centerIn: parent
                    spacing: Theme.space2
                    AppLabel {
                        width: Math.min(implicitWidth, segment.width - Theme.space2 - keyCaps.width)
                        horizontalAlignment: Text.AlignHCenter
                        text: segment.modelData.text
                        role: "detail"
                        font.weight: Theme.weightBold
                        color: segment.on ? Theme.text : Theme.textMuted
                    }
                    AppKeys {
                        id: keyCaps
                        small: true
                        keys: segment.modelData.keys ?? []
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }
                MouseArea {
                    id: area

                    anchors.fill: parent
                    hoverEnabled: true
                    onPressed: root.forceActiveFocus(Qt.MouseFocusReason)
                    onClicked: root.choose(segment.index)
                }
                AppToolTip {
                    text: segment.modelData.text
                    visible: area.containsMouse && (segment.modelData.iconName ?? "") !== ""
                }
            }
        }
    }
}
