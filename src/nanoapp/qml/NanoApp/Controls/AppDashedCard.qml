import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Shapes
import NanoApp.Theme

// The dashed "new" card at the end of a grid.
Control {
    id: root

    property string text
    property var keys: []
    // Set by a card grid, which holds the focus.
    property bool selected: false
    // Why it is disabled, shown as tooltip.
    property string disabledReason
    property bool focusShown: visualFocus
    // True while the mouse button is down on the card.
    readonly property bool down: area.pressed
    signal clicked

    implicitHeight: Theme.cardHeight
    implicitWidth: Theme.cardMinWidth
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.role: Accessible.Button
    Accessible.name: text
    Accessible.onPressAction: clicked()

    Keys.onReturnPressed: clicked()
    Keys.onEnterPressed: clicked()
    Keys.onSpacePressed: clicked()

    background: Item {
        Rectangle {
            visible: root.hovered || root.selected || root.down
            anchors.fill: parent
            radius: Theme.radiusLarge
            color: root.selected ? Theme.accentSoft : root.down ? Theme.surfacePressed : Theme.surfaceHover
        }
        Shape {
            anchors.fill: parent
            preferredRendererType: Shape.CurveRenderer

            ShapePath {
                strokeColor: !root.enabled ? Theme.divider : root.selected || root.focusShown ? Theme.accent : Theme.dividerStrong
                strokeWidth: Theme.borderWidth * 1.5
                strokeStyle: ShapePath.DashLine
                dashPattern: [3, 3]
                fillColor: Theme.clear

                PathRectangle {
                    x: Theme.borderWidth
                    y: Theme.borderWidth
                    width: root.width - Theme.borderWidth * 2
                    height: root.height - Theme.borderWidth * 2
                    radius: Theme.radiusLarge
                }
            }
        }
        Rectangle {
            objectName: "selectionRing"
            visible: root.focusShown
            anchors.fill: parent
            anchors.margins: -Theme.selectionRingWidth
            radius: Theme.radiusLarge + Theme.selectionRingWidth
            color: Theme.clear
            border.width: Theme.selectionRingWidth
            border.color: Theme.accentRing
            z: -1
        }
    }

    contentItem: Item {
        RowLayout {
            anchors.centerIn: parent
            width: Math.min(implicitWidth, parent.width - Theme.space4 * 2)
            spacing: Theme.space3 - Theme.borderWidth * 2

            Icon {
                name: "plus"
                size: Theme.iconMedium
                color: root.enabled ? Theme.textMuted : Theme.textDisabled
                Layout.alignment: Qt.AlignVCenter
            }
            AppLabel {
                text: root.text
                font.pixelSize: Theme.textName
                font.weight: Theme.weightMedium
                color: root.enabled ? Theme.textMuted : Theme.textDisabled
                Layout.fillWidth: true
                Layout.alignment: Qt.AlignVCenter
            }
            AppKeys {
                visible: root.keys.length > 0
                keys: root.keys
                Layout.alignment: Qt.AlignVCenter
            }
        }
    }

    MouseArea {
        id: area

        anchors.fill: parent
        onPressed: root.forceActiveFocus(Qt.MouseFocusReason)
        onClicked: root.clicked()
    }

    HoverHandler {
        id: reasonHover
    }
    AppToolTip {
        text: root.disabledReason
        visible: reasonHover.hovered && !root.enabled && root.disabledReason !== ""
    }
}
