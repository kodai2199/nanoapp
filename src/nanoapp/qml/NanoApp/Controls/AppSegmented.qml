pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Bridge
import NanoApp.Theme

// A row of mutually exclusive choices. `model`: `{value, text, iconName, keys, enabled, reason}` (with an icon the text is the
// accessible name and the tooltip; `keys` are key caps drawn after the text; `enabled: false` leaves the choice off, and
// `reason` is what its tooltip says). One Tab stop; Left and Right choose the neighbour.
Control {
    id: root

    property var model: []
    property var currentValue
    // The accessible name of the whole row.
    property string label
    // one choice under the other, when the row does not fit
    property bool stacked: false
    // The texts name quantities (`V_ds`): drawn with their subscripts, said plain.
    property bool quantities: false
    signal activated(var value)

    readonly property int currentIndex: {
        for (let i = 0; i < model.length; i++) {
            if (model[i].value === currentValue)
                return i
        }
        return -1
    }

    function choose(index: int): void {
        if (index >= 0 && index < model.length && index !== currentIndex && (model[index].enabled ?? true))
            activated(model[index].value)
    }

    // the nearest choice that is on, from `index` in direction `step` (-1 or 1); -1 when there is none
    function neighbour(index: int, step: int): int {
        for (let i = index + step; i >= 0 && i < model.length; i += step) {
            if (model[i].enabled ?? true)
                return i
        }
        return -1
    }

    implicitHeight: stacked ? model.length * Theme.segmentedHeight + padding * 2 : Theme.segmentedHeight
    // A segment; `wanted` is what it asks of its share of the width (set by its delegate).
    component Segment: Item {
        property real wanted: 0
    }

    // Segments share the width equally: each gets what the widest label wants, never less than the
    // usual width, so a long label (Italian "Lascia acceso") is not cut when the row has room.
    readonly property real segmentWidth: {
        let widest = Theme.controlHeight * 2
        for (let i = 0; i < segments.count; i++)
            widest = Math.max(widest, (segments.itemAt(i) as Segment)?.wanted ?? 0)
        return widest
    }
    function said(text: string): string {
        return quantities ? Format.plain(text) : text
    }

    implicitWidth: model.length * segmentWidth
    padding: Theme.focusWidth
    focusPolicy: Qt.StrongFocus
    Accessible.role: Accessible.Grouping
    Accessible.name: label
    Accessible.description: currentIndex >= 0 ? said(model[currentIndex].text) : ""

    Keys.onLeftPressed: choose(currentIndex < 0 ? neighbour(-1, 1) : neighbour(currentIndex, -1))
    Keys.onRightPressed: choose(neighbour(currentIndex, 1))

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
            id: segments
            model: root.model

            Segment {
                id: segment

                required property int index
                required property var modelData
                readonly property bool on: root.currentIndex === index
                readonly property string icon: modelData.iconName ?? ""
                readonly property bool available: modelData.enabled ?? true
                // Its label and key caps, with room each side.
                wanted: (icon !== "" ? Theme.iconSmall : segmentLabel.implicitWidth + ((modelData.keys ?? []).length > 0 ? Theme.space2 + keyCaps.implicitWidth : 0)) + Theme.space3 * 2

                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.preferredWidth: 1
                Layout.minimumWidth: 0
                Accessible.role: Accessible.RadioButton
                Accessible.name: root.said(modelData.text)
                Accessible.checked: on
            Accessible.checkable: true
            Accessible.focusable: true
            Accessible.onPressAction: root.choose(segment.index)

                Rectangle {
                    anchors.fill: parent
                    radius: Theme.radiusMedium
                    color: segment.on ? Theme.segmentThumb : area.containsMouse && segment.available ? Theme.surfaceHover : Theme.clear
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
                        id: segmentLabel
                        width: Math.min(implicitWidth, segment.width - Theme.space2 - keyCaps.width)
                        horizontalAlignment: Text.AlignHCenter
                        readonly property bool drawn: root.quantities && Format.plain(segment.modelData.text) !== segment.modelData.text
                        text: drawn ? Format.rich(segment.modelData.text) : root.said(segment.modelData.text)
                        textFormat: drawn ? Text.RichText : root.quantities ? Text.PlainText : Text.AutoText
                        // a rich text does not elide: cut it only when too wide, so a subscript's tail stays
                        clip: drawn && implicitWidth > width
                        role: "detail"
                        font.weight: Theme.weightBold
                        color: !segment.available ? Theme.textDisabled : segment.on ? Theme.text : Theme.textMuted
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
                    text: segment.available ? segment.modelData.text : (segment.modelData.reason ?? "")
                    visible: area.containsMouse && (segment.available ? (segment.modelData.iconName ?? "") !== "" : text !== "")
                }
            }
        }
    }
}
