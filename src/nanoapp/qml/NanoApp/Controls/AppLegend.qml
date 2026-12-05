pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import NanoApp.Theme

// The curves of a plot with several, one under the other: a line in the curve's colour and its name.
// `entries` is the plot's `series` (`{label, colour, others}`). A click on an entry, or Space and Enter
// on the one Up and Down chose, asks to hide the curve or show it again (`toggled`; `hidden` is the
// state, which the plot keeps). `othersText` names the folded curve. One Tab stop; the list scrolls
// when it is taller than `maximumHeight`.
Control {
    id: root
    objectName: "plotLegend"

    property var entries: []
    // the `colour` of every curve hidden: true
    property var hidden: ({})
    property string othersText
    property real maximumWidth: Theme.cardMinWidth
    property real maximumHeight: Theme.cardHeight * 2
    property int current: 0
    signal toggled(var entry)

    readonly property int rowHeight: Theme.space5
    readonly property real swatchWidth: Theme.space4 + Theme.space1

    function nameOf(entry): string {
        return entry.others ? othersText : entry.label
    }
    function isHidden(entry): bool {
        return hidden[entry.colour] === true
    }
    function choose(index: int): void {
        if (entries.length === 0)
            return
        current = Math.max(0, Math.min(entries.length - 1, index))
        list.positionViewAtIndex(current, ListView.Contain)
    }
    function toggle(index: int): void {
        if (index >= 0 && index < entries.length)
            toggled(entries[index])
    }

    implicitWidth: Math.min(maximumWidth, Theme.space2 + swatchWidth + Theme.space2 + labelWidth + Theme.space2)
    // whole rows only: the last one is never cut in half; when some do not fit, the last row says how many
    readonly property int fitRows: Math.max(1, Math.floor(maximumHeight / rowHeight))
    readonly property bool overflowing: entries.length > fitRows
    readonly property int listRows: overflowing ? Math.max(1, fitRows - 1) : entries.length
    readonly property int moreRows: overflowing ? entries.length - listRows : 0
    implicitHeight: (listRows + (overflowing && fitRows > 1 ? 1 : 0)) * rowHeight
    focusPolicy: Qt.StrongFocus
    activeFocusOnTab: true
    onEntriesChanged: if (current >= entries.length) current = Math.max(0, entries.length - 1)

    Accessible.role: Accessible.List
    Accessible.name: qsTr("Curves")
    Accessible.focusable: true

    Keys.onUpPressed: choose(current - 1)
    Keys.onDownPressed: choose(current + 1)
    Keys.onPressed: event => {
        if (event.key === Qt.Key_Home) {
            choose(0)
            event.accepted = true
        } else if (event.key === Qt.Key_End) {
            choose(entries.length - 1)
            event.accepted = true
        } else if (event.key === Qt.Key_Space || event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
            toggle(current)
            event.accepted = true
        }
    }

    // the widest name sets the width (never wider than `maximumWidth`)
    property real labelWidth: 0
    function measure(): void {
        let most = 0
        for (let i = 0; i < probes.count; i++)
            most = Math.max(most, probes.itemAt(i)?.implicitWidth ?? 0)
        labelWidth = Math.ceil(most)
    }
    Repeater {
        id: probes
        model: root.entries
        onCountChanged: root.measure()
        Text {
            required property var modelData
            visible: false
            text: root.nameOf(modelData)
            font.family: Theme.fontFamily
            font.pixelSize: Theme.textDetail
            font.features: Theme.tabularDigits
            onImplicitWidthChanged: root.measure()
        }
    }

    contentItem: Item {
        ListView {
            id: list
            objectName: "legendList"
            width: parent.width
            height: root.listRows * root.rowHeight
            clip: true
            model: root.entries
            interactive: contentHeight > height
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: AppScrollBar {}
            delegate: Item {
                id: row
                required property var modelData
                required property int index
                readonly property bool off: root.isHidden(modelData)
                objectName: "legendEntry"
                width: ListView.view.width
                height: root.rowHeight
                Accessible.role: Accessible.CheckBox
                Accessible.name: root.nameOf(modelData)
                Accessible.checkable: true
                Accessible.checked: !off
                Accessible.onPressAction: root.toggled(modelData)

                Rectangle {
                    anchors.fill: parent
                    anchors.topMargin: 1
                    anchors.bottomMargin: 1
                    radius: Theme.radiusSmall
                    color: hover.hovered ? Theme.surfaceHover : Theme.clear
                }
                // a line with a dot: what the curve looks like in the plot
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
                        color: Theme.curveColor(row.modelData.colour)
                    }
                    Rectangle {
                        anchors.centerIn: parent
                        width: Theme.space2 - 1
                        height: width
                        radius: width / 2
                        color: Theme.curveColor(row.modelData.colour)
                    }
                }
                Text {
                    objectName: "legendLabel"
                    x: swatch.x + swatch.width + Theme.space2
                    width: parent.width - x - Theme.space1
                    height: parent.height
                    verticalAlignment: Text.AlignVCenter
                    text: root.nameOf(row.modelData)
                    elide: Text.ElideRight
                    color: row.off ? Theme.textFaint : Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.textDetail
                    font.features: Theme.tabularDigits
                }
                FocusRing {
                    visible: root.visualFocus && root.current === row.index
                    outside: false
                    controlRadius: Theme.radiusSmall
                }
                HoverHandler {
                    id: hover
                    cursorShape: Qt.PointingHandCursor
                }
                TapHandler {
                    onTapped: {
                        root.forceActiveFocus(Qt.MouseFocusReason)
                        root.current = row.index
                        root.toggled(row.modelData)
                    }
                }
            }
        }
        // some rows do not fit: say how many
        Text {
            objectName: "legendMore"
            visible: root.overflowing
            y: root.listRows * root.rowHeight
            x: Theme.space2
            width: parent.width - Theme.space2 * 2
            height: root.rowHeight
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
            text: qsTr("+%n more", "", root.moreRows)
            color: Theme.textMuted
            font.family: Theme.fontFamily
            font.pixelSize: Theme.textDetail
            font.features: Theme.tabularDigits
        }
    }
}
