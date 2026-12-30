import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// One entry of the run queue: its place, the experiment, the parameters that differ (tabular digits) and a tag
// (`tagText`, "next" for the first). While it has the keyboard it shows its keys line: Alt Up/Down move, Del
// remove, Edit. The row only says what was asked (`moveRequested(by)`, `removeRequested`, `editRequested`);
// the queue is the caller's.
AppRow {
    id: root

    property int position: 1
    property string experiment
    property string parameters
    property string tagText
    // The lines the person confirmed before the run (F9, Q4), in the app's language; empty: none shown. The
    // first line shows, "Show more" opens the others.
    property var confirmation: []
    property bool summaryOpen: false
    // In a choice of several runs (the card keeps it): a bar in the well colour, as a run in Runs.
    property bool marked: false
    // a hold point sits right above this run: H and the menu take it away instead of putting one
    property bool holdAbove: false
    readonly property alias experimentLabel: experimentLabel
    readonly property alias tagLabel: tag
    readonly property alias summary: summaryBlock
    readonly property alias summaryLines: summaryLines
    readonly property alias summaryMore: summaryMore
    readonly property alias keysLine: keysLine
    readonly property alias editLink: editLink
    readonly property alias rowMenu: menu
    // the keys line: a click elsewhere folds it only once no second press of a double click can come, or the
    // rows under it would move from under the pointer
    property bool keysShown: false
    onFocusShownChanged: {
        keysFold.stop()
        if (root.focusShown)
            root.keysShown = true
        else
            Qt.callLater(() => {
                if (root.focusShown)
                    return  // back already
                if (Tree.byMouse(root))
                    keysFold.start()
                else
                    root.keysShown = false
            })
    }
    Timer {
        id: keysFold
        interval: Math.min(Application.styleHints.mouseDoubleClickInterval, 500)
        onTriggered: root.keysShown = false
    }

    signal moveRequested(int by)
    signal removeRequested
    signal editRequested
    signal holdRequested
    signal seriesRequested

    implicitHeight: body.implicitHeight + Theme.space2 * 2
    leftPadding: Theme.space3
    rightPadding: Theme.space3 + Theme.controlHeightSmall // room for the ⋯ button, laid over the right end
    topPadding: Theme.space2
    bottomPadding: Theme.space2
    accessibleTitle: position + ". " + experiment + " " + parameters
    Accessible.description: tagText
    Layout.fillWidth: true
    Layout.minimumWidth: 0

    hasMenu: true
    menuLabel: qsTr("More for this run")
    onActivated: editRequested()
    onMenuRequested: where => menu.openAt(root, where)
    Keys.onUpPressed: event => {
        event.accepted = (event.modifiers & Qt.AltModifier) !== 0
        if (event.accepted)
            moveRequested(-1)
    }
    Keys.onDownPressed: event => {
        event.accepted = (event.modifiers & Qt.AltModifier) !== 0
        if (event.accepted)
            moveRequested(1)
    }
    // a held Delete would empty the queue entry by entry: only its first press removes
    Keys.onDeletePressed: event => { if (!event.isAutoRepeat) removeRequested() }
    // H toggles the hold point above this run (a held key does it once)
    Keys.onPressed: event => {
        if (event.key === Qt.Key_H && event.modifiers === Qt.NoModifier) {
            if (!event.isAutoRepeat)
                holdRequested()
            event.accepted = true
        } else if (event.key === Qt.Key_S && event.modifiers === Qt.NoModifier) {
            if (!event.isAutoRepeat)
                seriesRequested()
            event.accepted = true
        }
    }

    background: Rectangle {
        radius: Theme.radiusMedium
        color: root.marked ? Theme.surfaceSelected : root.down ? Theme.surfacePressed : root.hot || root.focusShown ? Theme.surfaceHover : Theme.clear
        border.width: Theme.borderWidth
        border.color: root.focusShown ? Theme.focus : Theme.divider

        Rectangle {
            visible: root.marked
            width: Theme.focusWidth
            height: parent.height
            radius: Theme.radiusMedium
            color: Theme.accent
        }

        FocusRing {
            visible: root.focusShown
            outside: false
            controlRadius: Theme.radiusMedium
        }
    }

    contentItem: ColumnLayout {
        id: body

        spacing: Theme.space1

        // the tag rides the first line while title, values and tag all fit in it; if not it drops to a line of
        // its own under the title, so it never takes room from them
        GridLayout {
            id: first

            readonly property bool tagBelow: position.Layout.preferredWidth + experimentLabel.implicitWidth
                + parametersText.implicitWidth + tag.implicitWidth + columnSpacing * 3 > width

            columns: 4
            columnSpacing: Theme.space2
            rowSpacing: Theme.space1
            Layout.fillWidth: true

            AppLabel {
                id: position
                objectName: "position"
                text: root.position
                role: "detail"
                Layout.preferredWidth: Math.max(Theme.space3, implicitWidth)
            }
            AppLabel {
                id: experimentLabel
                objectName: "experiment"
                text: root.experiment
                role: "strong"
                Layout.maximumWidth: Math.ceil(implicitWidth)
                Layout.fillWidth: true
            }
            AppLabel {
                id: parametersText
                objectName: "parameters"
                quantity: root.parameters
                elide: Text.ElideRight
                color: Theme.textSecondary
                role: "detail"
                Layout.fillWidth: true
            }
            AppTag {
                id: tag
                objectName: "tag"
                Layout.row: first.tagBelow ? 1 : 0
                Layout.column: first.tagBelow ? 1 : 3
                Layout.columnSpan: first.tagBelow ? 2 : 1
                visible: root.tagText !== ""
                text: root.tagText
                tone: "success"
            }
        }
        ColumnLayout {
            id: summaryBlock
            objectName: "summary"
            visible: root.confirmation.length > 0
            spacing: Theme.space1
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.leftMargin: position.Layout.preferredWidth + first.columnSpacing

            Repeater {
                id: summaryLines
                model: root.summaryOpen ? root.confirmation : root.confirmation.slice(0, 1)

                AppLabel {
                    required property string modelData

                    objectName: "summaryLine"
                    quantity: modelData  // a plugin's words: never markup
                    role: "detail"
                    color: Theme.textSecondary
                    wrap: true
                    Layout.fillWidth: true
                }
            }
            // A button: a Tab stop, with a name for a screen reader; Space and Enter act.
            AppButton {
                id: summaryMore
                objectName: "summaryMore"
                visible: root.confirmation.length > 1
                text: root.summaryOpen ? qsTr("Show less") : qsTr("Show more")
                variant: "quiet"
                small: true
                Layout.fillWidth: false
                Layout.leftMargin: -leftPadding
                onClicked: root.summaryOpen = !root.summaryOpen
            }
        }
        Flow {
            id: keysLine
            objectName: "keysLine"
            visible: root.keysShown
            spacing: Theme.space1 * 2
            Layout.fillWidth: true
            Layout.preferredWidth: 0 // wraps at the row's width, never widens it
            Layout.minimumWidth: 0

        RowLayout {
            spacing: Theme.space1
            AppKeys {
                keys: [KeyLabels.alt, "↑", "↓"]
                small: true
            }
            AppLabel {
                text: qsTr("move")
                role: "detail"
            }
        }
        RowLayout {
            spacing: Theme.space1
            AppKeys {
                keys: [KeyLabels.del]
                small: true
            }
            AppLabel {
                text: qsTr("remove")
                role: "detail"
            }
        }
        RowLayout {
            spacing: Theme.space1
            AppKeys {
                keys: [KeyLabels.h]
                small: true
            }
            AppLabel {
                text: qsTr("hold before")
                role: "detail"
            }
        }
        RowLayout {
            spacing: Theme.space1
            AppKeys {
                keys: [KeyLabels.shift, "↑", "↓"]
                small: true
            }
            AppLabel {
                text: qsTr("select")
                role: "detail"
            }
        }
        RowLayout {
            spacing: Theme.space1
            AppKeys {
                keys: [KeyLabels.s]
                small: true
            }
            AppLabel {
                text: qsTr("series")
                role: "detail"
            }
        }
        AppLabel {
            id: editLink
            objectName: "editLink"
            text: qsTr("Edit")
            role: "detail"
            color: Theme.accentText
            font.weight: Theme.weightBold

            TapHandler {
                onTapped: root.editRequested()
            }
        }
        }
    }

    AppMenu {
        id: menu
        items: [
            ...(root.confirmation.length > 1 ? [{ id: "summary", text: root.summaryOpen ? qsTr("Show less") : qsTr("Show more") }, { separator: true }] : []), // lint-ok: id of menu entry, not shown
            { id: "edit", text: qsTr("Edit"), keys: [KeyLabels.enter], iconName: "pencil" }, // lint-ok: the id of a menu entry, not shown
            { id: "hold", text: root.holdAbove ? qsTr("Remove the hold before this run") : qsTr("Hold before this run"), keys: [KeyLabels.h] }, // lint-ok: the id of a menu entry, not shown
            { separator: true },
            { id: "up", text: qsTr("Move up"), keys: [KeyLabels.alt, "↑"] }, // lint-ok: the id of a menu entry, not shown
            { id: "down", text: qsTr("Move down"), keys: [KeyLabels.alt, "↓"] }, // lint-ok: the id of a menu entry, not shown
            { separator: true },
            { id: "remove", text: qsTr("Remove"), keys: [KeyLabels.del], danger: true, iconName: "trash-2" }, // lint-ok: the id of a menu entry, not shown
            { separator: true },
            { id: "series", text: qsTr("Repeat as a series…"), keys: [KeyLabels.s] } // lint-ok: the id of a menu entry, not shown
        ]
        onTriggered: itemId => {
            if (itemId === "summary")
                root.summaryOpen = !root.summaryOpen
            else if (itemId === "edit")
                root.editRequested()
            else if (itemId === "hold")
                root.holdRequested()
            else if (itemId === "up")
                root.moveRequested(-1)
            else if (itemId === "down")
                root.moveRequested(1)
            else if (itemId === "remove")
                root.removeRequested()
            if (itemId === "series")
                root.seriesRequested()
        }
    }
}
