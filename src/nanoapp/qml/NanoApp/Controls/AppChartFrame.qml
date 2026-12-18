pragma ComponentBehavior: Bound
import QtQuick
import NanoApp.Bridge
import NanoApp.Theme

// The frame of a chart: axis lines or a border, the ticks with their labels and the two axis
// titles, drawn around `area` (a rect in this item's pixels) from the data a feed gives (`xTicks`
// and `yTicks` are lists of `{at, label}`, `at` 0..1 along the axis; `xTitle` and `yTitle`).
// `framed` false is a plot: a grid line at every tick and the two axis lines. `framed` true is
// a map: a border round the area and a short mark outside it at each tick. The content (curves,
// cells) is the parent's, drawn inside `area`. `leftRoom` is the room the y labels and the title
// need left of the area; the parent takes it as its left margin.
Item {
    id: root

    property rect area: Qt.rect(0, 0, 0, 0)
    property var xTicks: []
    property var yTicks: []
    property string xTitle
    property string yTitle
    // a plot's right axis: its labels and title, in `y2Colour`
    property var y2Ticks: []
    property string y2Title
    property color y2Colour: Theme.textMuted
    property bool framed: false

    // the widest y label and the rotated title (its right edge at space3 + half its height) side by side
    readonly property real leftRoom: Math.max(Theme.space7 + Theme.space2,
        Math.ceil(Theme.space3 + yTitleText.height / 2) + Theme.space1 + yProbe.widest + Theme.space2)

    // the room the right axis needs: its labels, then its rotated title
    readonly property real rightRoom: y2Ticks.length === 0 ? 0
        : Theme.space2 + y2Probe.widest + Theme.space2 + y2TitleText.height + Theme.space1

    anchors.fill: parent

    TickProbe {
        id: yProbe
        labels: root.yTicks
    }

    TickProbe {
        id: y2Probe
        labels: root.y2Ticks
    }

    Repeater {
        model: root.xTicks
        delegate: Item {
            id: xTick
            required property var modelData
            readonly property real at: root.area.x + modelData.at * root.area.width
            Rectangle {
                x: xTick.at
                y: root.framed ? root.area.y + root.area.height + Theme.borderWidth : root.area.y
                width: Theme.borderWidth
                height: root.framed ? Theme.space1 : root.area.height
                color: root.framed ? Theme.dividerStrong : Theme.divider
            }
            Text {
                x: xTick.at - width / 2
                y: root.area.y + root.area.height + Theme.space1 + (root.framed ? Theme.space1 : 2)
                text: xTick.modelData.label
                color: Theme.textMuted
                font.family: Theme.fontFamily
                font.pixelSize: Theme.textCaps
                font.features: Theme.tabularDigits
            }
        }
    }
    Repeater {
        model: root.yTicks
        delegate: Item {
            id: yTick
            required property var modelData
            readonly property real at: root.area.y + (1 - modelData.at) * root.area.height
            Rectangle {
                x: root.framed ? root.area.x - Theme.space1 - Theme.borderWidth : root.area.x
                y: yTick.at
                width: root.framed ? Theme.space1 : root.area.width
                height: Theme.borderWidth
                color: root.framed ? Theme.dividerStrong : Theme.divider
            }
            Text {
                objectName: "yLabel"
                x: root.area.x - width - Theme.space2
                y: yTick.at - height / 2
                text: yTick.modelData.label
                color: Theme.textMuted
                font.family: Theme.fontFamily
                font.pixelSize: Theme.textCaps
                font.features: Theme.tabularDigits
            }
        }
    }

    Repeater {
        model: root.y2Ticks
        delegate: Text {
            id: y2Tick
            required property var modelData
            objectName: "y2Label"
            x: root.area.x + root.area.width + Theme.space2
            y: root.area.y + (1 - modelData.at) * root.area.height - height / 2
            text: modelData.label
            color: root.y2Colour
            font.family: Theme.fontFamily
            font.pixelSize: Theme.textCaps
            font.features: Theme.tabularDigits
        }
    }

    // a plot's two axis lines
    Rectangle {
        visible: !root.framed
        x: root.area.x
        y: root.area.y
        width: Theme.borderWidth
        height: root.area.height
        color: Theme.dividerStrong
    }
    Rectangle {
        visible: !root.framed
        x: root.area.x
        y: root.area.y + root.area.height
        width: root.area.width
        height: Theme.borderWidth
        color: Theme.dividerStrong
    }
    // a map's border
    Rectangle {
        visible: root.framed
        x: root.area.x - Theme.borderWidth
        y: root.area.y - Theme.borderWidth
        width: root.area.width + Theme.borderWidth * 2
        height: root.area.height + Theme.borderWidth * 2
        color: Theme.clear
        border.width: Theme.borderWidth
        border.color: Theme.dividerStrong
    }

    Text {
        objectName: "xTitle"
        x: root.area.x + (root.area.width - width) / 2
        y: parent.height - height - Theme.space1
        text: Format.rich(root.xTitle)
        textFormat: Text.RichText  // a name may carry a subscript (V_ds)
        color: Theme.textMuted
        font.family: Theme.fontFamily
        font.pixelSize: Theme.textDetail
    }
    Text {
        id: y2TitleText
        objectName: "y2Title"
        visible: root.y2Ticks.length > 0
        x: root.area.x + root.area.width + Theme.space2 * 2 + y2Probe.widest + height / 2 - width / 2
        y: root.area.y + (root.area.height - height) / 2
        rotation: 90
        text: Format.rich(root.y2Title)
        textFormat: Text.RichText
        color: root.y2Colour
        font.family: Theme.fontFamily
        font.pixelSize: Theme.textDetail
    }
    Text {
        id: yTitleText
        objectName: "yTitle"
        x: Theme.space3 - width / 2
        y: root.area.y + (root.area.height - height) / 2
        rotation: -90
        text: Format.rich(root.yTitle)
        textFormat: Text.RichText
        color: Theme.textMuted
        font.family: Theme.fontFamily
        font.pixelSize: Theme.textDetail
    }
}
