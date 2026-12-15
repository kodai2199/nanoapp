pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme

// A list one chooses from with the keyboard, as one Tab stop: Up and Down move, Home and End jump,
// Enter (or a double click) activates. `items` is a list of `{text, icon}`; `current` is the
// chosen row. The list holds focus and the state; a row's look is its `rowContent`. Rows the
// `selectable` predicate refuses (headings) are skipped by the keys and ignore clicks. Another
// field that keeps the focus (a search field) drives the list by `next`, `previous`, `first`,
// `last` and `activate`.
Control {
    id: root

    property var items: []
    property int current: 0
    property real rowHeight: Theme.controlHeightLarge
    // Rows shown before the list scrolls.
    property int maxRows: 6
    // objectNames of a row and its text.
    property string rowName
    property string textName
    // Room kept free below the rows, for a line the owner draws there.
    property real reserve: 0
    // item => bool: false rows are skipped and cannot be chosen. Null: every row can.
    property var selectable: null
    // item => string: the row's accessible name. Null: the item's `text`.
    property var nameOf: null
    // True: one click activates (after choosing), and a double click adds nothing to it.
    property bool clickActivates: false
    // What a row shows: the root Item draws the whole row (its background and hover too) and
    // declares `entry` (the item), `index` and `picked` (this row is the chosen one), which the list
    // sets, and an `implicitHeight` (the row's height). Default: the icon and the text.
    property Component rowContent: plainRow
    readonly property alias list: view

    // The chosen row changed, by key or click.
    signal chosen(int index)
    // Enter or double click on the chosen row.
    signal activated(int index)
    // A row was clicked with the mouse (after `chosen`).
    signal clicked(int index)

    function canChoose(index: int): bool {
        return index >= 0 && index < items.length && (selectable === null || selectable(items[index]))
    }

    function pick(index: int): void {
        if (index === current)
            return
        current = index
        if (index >= 0)
            chosen(index)
    }

    // Row `index`, held to the list's ends; nothing happens when it cannot be chosen.
    function choose(index: int): void {
        const next = Math.max(0, Math.min(items.length - 1, index))
        if (canChoose(next))
            pick(next)
    }

    // `by` choosable rows down (up when negative), stopping at the ends.
    function move(by: int): void {
        const step = by < 0 ? -1 : 1
        let found = current
        let left = Math.abs(by)
        for (let i = current + step; i >= 0 && i < items.length && left > 0; i += step) {
            if (canChoose(i)) {
                found = i
                left--
            }
        }
        pick(found)
    }

    function next(): void {
        move(1)
    }

    function previous(): void {
        move(-1)
    }

    // The first choosable row, or -1 when there is none.
    function first(): void {
        let found = -1
        for (let i = 0; i < items.length && found < 0; i++)
            found = canChoose(i) ? i : -1
        pick(found)
    }

    function last(): void {
        let found = -1
        for (let i = items.length - 1; i >= 0 && found < 0; i--)
            found = canChoose(i) ? i : -1
        pick(found)
    }

    // Takes the chosen row, as Enter does.
    function activate(): void {
        if (canChoose(current))
            activated(current)
    }

    focusPolicy: Qt.StrongFocus
    padding: 0
    implicitHeight: Math.min(view.contentHeight, rowHeight * maxRows) + reserve
    implicitWidth: Theme.space7 * Theme.space2
    Accessible.role: Accessible.List
    onCurrentChanged: view.positionViewAtIndex(Math.max(0, current), ListView.Contain)

    Keys.onPressed: event => {
        event.accepted = true
        switch (event.key) {
        case Qt.Key_Up:
            root.previous()
            break
        case Qt.Key_Down:
            root.next()
            break
        case Qt.Key_Home:
            root.first()
            break
        case Qt.Key_End:
            root.last()
            break
        case Qt.Key_Return:
        case Qt.Key_Enter:
            if (root.items.length > 0)
                root.activate()
            else
                event.accepted = false
            break
        default:
            event.accepted = false
        }
    }

    Component {
        id: plainRow

        Item {
            id: line
            readonly property alias nameLabel: nameLabel

            property var entry
            property int index
            property bool picked
            readonly property string glyph: entry?.icon ?? ""

            implicitHeight: root.rowHeight

            HoverHandler {
                id: hover
            }

            Rectangle {
                anchors.fill: parent
                radius: Theme.radiusMedium
                color: line.picked ? Theme.surfaceSelected : hover.hovered ? Theme.surfaceHover : Theme.clear
                border.width: line.picked && root.visualFocus ? Theme.focusWidth : 0
                border.color: Theme.accent
            }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: Theme.space3
                anchors.rightMargin: Theme.space3
                spacing: Theme.space2

                Icon {
                    visible: line.glyph !== ""
                    name: line.glyph
                    size: Theme.iconSmall
                    color: line.picked ? Theme.accent : Theme.textMuted
                    Layout.alignment: Qt.AlignVCenter
                }

                AppLabel {
                    id: nameLabel
                objectName: root.textName
                    text: line.entry?.text ?? ""
                    font.weight: line.picked ? Theme.weightBold : Theme.weightRegular
                    elide: Text.ElideRight
                    Layout.fillWidth: true
                    Layout.alignment: Qt.AlignVCenter
                }
            }
        }
    }

    ListView {
        id: view

        anchors.fill: parent
        anchors.bottomMargin: root.reserve
        clip: true
        model: root.items
        boundsBehavior: Flickable.StopAtBounds
        currentIndex: root.current

        ScrollBar.vertical: AppScrollBar {}

        delegate: Item {
            id: row

            required property int index
            required property var modelData
            readonly property bool choosable: root.canChoose(index)
            readonly property bool picked: root.current === index && choosable
            property Item content

            objectName: root.rowName
            width: view.width
            height: content ? content.implicitHeight : root.rowHeight
            Accessible.role: Accessible.ListItem
            Accessible.name: root.nameOf ? root.nameOf(modelData) : (modelData.text ?? "")
            Accessible.selected: picked

            // Made here, not by a Loader, so the content has its `entry` before it first evaluates.
            Component.onCompleted: {
                content = root.rowContent.createObject(row, {
                    entry: modelData,
                    index: index,
                    picked: picked
                })
                content.width = Qt.binding(() => row.width)
            }
            onPickedChanged: if (content)
                content.picked = picked

            MouseArea {
                anchors.fill: parent
                z: 1
                enabled: row.choosable
                onPressed: root.forceActiveFocus(Qt.MouseFocusReason)
                onClicked: {
                    root.choose(row.index)
                    root.clicked(row.index)
                    if (root.clickActivates)
                        root.activated(row.index)
                }
                onDoubleClicked: if (!root.clickActivates)
                    root.activated(row.index)
            }
        }
    }
}
