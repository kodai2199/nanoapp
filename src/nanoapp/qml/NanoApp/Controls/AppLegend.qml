pragma ComponentBehavior: Bound

import QtQuick
import NanoApp.Bridge
import NanoApp.Theme

// The curves of a plot with several, one under the other: a line in the curve's colour and its name.
// `entries` is the plot's `series` (`{label, colour, others}`). A click on an entry, or Space and Enter
// on the one Up and Down chose, asks to hide the curve or show it again (`toggled`; `hidden` is the
// state, which the plot keeps). `othersText` names the folded curve. One Tab stop; the list scrolls
// when it is taller than `maximumHeight`.
AppChoiceList {
    id: root

    objectName: "plotLegend"

    property var entries: []
    // `colour` of every curve that is hidden: true.
    property var hidden: ({})
    property string othersText
    property real maximumWidth: Theme.cardMinWidth
    property real maximumHeight: Theme.cardHeight * 2
    readonly property real swatchWidth: Theme.space4 + Theme.space1
    // The widest name sets the width (never wider than `maximumWidth`).
    property real labelWidth: 0
    // Whole rows only: the last one is never cut in half; when some do not fit, the last row says how many.
    readonly property int fitRows: Math.max(1, Math.floor(maximumHeight / rowHeight))
    readonly property bool overflowing: entries.length > fitRows
    readonly property int listRows: overflowing ? Math.max(1, fitRows - 1) : entries.length
    readonly property int moreRows: overflowing ? entries.length - listRows : 0

    signal toggled(var entry)

    // A curve's name as rich text: a quantity's subscripts drawn (`V_g 1 V`); the name of a run
    // (`quantity` false: the comparison's legend) is the user's own words, shown as they are.
    function shown(entry): string {
        return entry.quantity === false ? Format.escaped(entry.label) : Format.rich(entry.label)
    }

    // Only a name with a subscript is drawn as rich text, which does not elide.
    function drawn(entry): bool {
        return !entry.others && entry.quantity !== false && Format.plain(entry.label) !== entry.label
    }
    function textOf(entry): string {
        return drawn(entry) ? shown(entry) : nameOf(entry)
    }

    function isHidden(entry): bool {
        return hidden[entry.colour] === true
    }

    function toggle(index: int): void {
        if (index >= 0 && index < entries.length)
            toggled(entries[index])
    }

    function measure(): void {
        let most = 0
        for (let i = 0; i < probes.count; i++)
            most = Math.max(most, probes.itemAt(i)?.implicitWidth ?? 0)
        labelWidth = Math.ceil(most)
    }

    items: entries
    rowHeight: Theme.space5
    reserve: overflowing && fitRows > 1 ? rowHeight : 0
    nameOf: entry => entry.others ? root.othersText : (entry.quantity === false ? entry.label : Format.plain(entry.label))
    implicitWidth: Math.min(maximumWidth, Theme.space2 + swatchWidth + Theme.space2 + labelWidth + Theme.space2)
    implicitHeight: (listRows + (overflowing && fitRows > 1 ? 1 : 0)) * rowHeight
    activeFocusOnTab: true
    onEntriesChanged: if (current >= entries.length)
        current = Math.max(0, entries.length - 1)
    onClicked: index => toggle(index)
    onActivated: index => toggle(index)
    Keys.onSpacePressed: activate()
    Accessible.name: qsTr("Curves")
    Accessible.focusable: true

    Repeater {
        id: probes

        model: root.entries
        onCountChanged: root.measure()

        AppLabel {
            required property var modelData

            visible: false
            text: root.textOf(modelData)
            textFormat: root.drawn(modelData) ? Text.RichText : Text.PlainText
            role: "detail"
            onImplicitWidthChanged: root.measure()
        }
    }

    rowContent: Component {
        Item {
            id: row

            property var entry
            property int index
            property bool picked
            readonly property bool off: root.isHidden(entry)
            readonly property Item label: nameText

            objectName: "legendEntry"
            implicitHeight: root.rowHeight
            Accessible.role: Accessible.CheckBox
            Accessible.name: root.nameOf(entry)
            Accessible.checkable: true
            Accessible.checked: !off
            Accessible.onPressAction: root.toggled(entry)

            Rectangle {
                anchors.fill: parent
                anchors.topMargin: 1
                anchors.bottomMargin: 1
                radius: Theme.radiusSmall
                color: hover.hovered ? Theme.surfaceHover : Theme.clear
            }

            // A line with a dot: what the curve looks like in the plot.
            Item {
                id: swatch

                x: Theme.space2
                width: root.swatchWidth
                height: parent.height
                opacity: row.off ? 0.35 : 1

                Rectangle {
                    anchors.verticalCenter: parent.verticalCenter
                    width: parent.width
                    height: 2
                    radius: 1
                    color: Theme.curveColor(row.entry.colour)
                }

                Rectangle {
                    anchors.centerIn: parent
                    width: Theme.space2 - 1
                    height: width
                    radius: width / 2
                    color: Theme.curveColor(row.entry.colour)
                }
            }

            AppLabel {
                id: nameText
                objectName: "legendLabel"
                x: swatch.x + swatch.width + Theme.space2
                width: parent.width - x - Theme.space1
                height: parent.height
                verticalAlignment: Text.AlignVCenter
                text: root.textOf(row.entry)
                textFormat: root.drawn(row.entry) ? Text.RichText : Text.PlainText
                clip: root.drawn(row.entry)
                elide: Text.ElideRight
                color: row.off ? Theme.textFaint : Theme.textSecondary
                role: "detail"
            }

            FocusRing {
                visible: root.visualFocus && row.picked
                outside: false
                controlRadius: Theme.radiusSmall
            }

            HoverHandler {
                id: hover

                cursorShape: Qt.PointingHandCursor
            }
        }
    }

    // Some rows do not fit: say how many.
    AppLabel {
        objectName: "legendMore"
        visible: root.overflowing
        y: root.listRows * root.rowHeight
        x: Theme.space2
        width: parent.width - Theme.space2 * 2
        height: root.rowHeight
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
        text: qsTr("+%n more", "", root.moreRows)
        role: "detail"
    }
}
