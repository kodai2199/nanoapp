import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// A state shown with colour and words. `status`: "idle" (grey), "busy" (a small spinner instead of the
// dot), "ok", "accent" (a run going), "warn" or "bad". The text wraps to two lines, then elides. The gap between the dot (or the
// spinner) and the text is one token, whatever the state; the halo of the dot is drawn in the room the
// component keeps at its left. `quiet`: muted detail text and a smaller dot without halo, for a line
// of small print under a reading.
RowLayout {
    id: root

    property string text
    property string status: "idle"
    property bool quiet: false
    // A quiet one whose status is "bad" has its words in the danger colour too, not only its dot.
    property bool dangerText: false
    property int maxLines: 2
    // The whole text in a tooltip while it is cut (a card with a tooltip of its own turns this off).
    property bool tooltip: true
    readonly property bool truncated: label.truncated
    // Which end of a text that does not fit is cut (Text.ElideRight, or Text.ElideLeft: the end of the text stays).
    property int elide: Text.ElideRight
    readonly property color tint: status === "ok" ? Theme.success
        : status === "accent" ? Theme.accent
        : status === "warn" ? Theme.warning
        : status === "bad" ? Theme.danger : Theme.textFaint
    readonly property bool busy: status === "busy"
    // The busy sign's size (the logo, drawn by `AppBusy`).
    property real busySize: Theme.iconTiny
    readonly property real dotSize: quiet ? Theme.stateDotSize * 3 / 4 : Theme.stateDotSize
    readonly property real halo: quiet ? 0 : Theme.stateDotHalo
    // The width it wants on one line, whatever width it is given (`implicitWidth` shrinks with the text's room).
    readonly property real naturalWidth: root.halo + cell.implicitWidth + spacing + Math.ceil(measure.advanceWidth)
    // The first line of the text, where the dot is centred.
    readonly property real firstLine: label.lineCount > 0 ? label.height / label.lineCount : label.height

    spacing: quiet ? Theme.space2 - Theme.space1 / 2 : Theme.space2
    Accessible.role: Accessible.StaticText
    Accessible.name: text

    Item {
        id: cell

        implicitWidth: root.busy ? root.busySize : root.dotSize
        implicitHeight: root.busy ? root.busySize : root.dotSize + root.halo * 2
        Layout.alignment: Qt.AlignTop
        Layout.leftMargin: root.halo
        Layout.topMargin: Math.max(0, (root.firstLine - implicitHeight) / 2)
        Accessible.ignored: true

        Rectangle {
            objectName: "halo"
            visible: !root.quiet && (root.status === "ok" || root.status === "accent" || root.status === "warn" || root.status === "bad")
            anchors.centerIn: parent
            width: root.dotSize + root.halo * 2
            height: width
            radius: width / 2
            color: root.tint
            opacity: 0.2
        }
        Rectangle {
            objectName: "dot"
            visible: !root.busy
            anchors.centerIn: parent
            width: root.dotSize
            height: width
            radius: width / 2
            color: root.tint
        }
        AppBusy {
            objectName: "spinner"
            visible: root.busy
            running: root.busy
            anchors.centerIn: parent
            size: parent.width
        }
    }
    TextMetrics {
        id: measure
        font: label.font
        text: root.text
    }
    HoverHandler {
        id: hover
    }
    AppToolTip {
        objectName: "stateDotTip"
        text: root.text
        visible: root.tooltip && hover.hovered && root.truncated
    }
    AppLabel {
        id: label

        text: root.text
        wrap: true
        elide: root.elide
        maximumLineCount: root.maxLines
        font.pixelSize: root.quiet || root.status === "bad" ? Theme.textDetail : Theme.textBody
        font.weight: root.quiet ? Theme.weightRegular : Theme.weightMedium
        color: root.status === "bad" && root.dangerText ? Theme.danger : root.quiet ? Theme.textMuted : root.status === "bad" ? Theme.danger : Theme.textSecondary
        Layout.fillWidth: true
        Layout.alignment: Qt.AlignTop
    }
}
