pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// Several runs side by side: the plots they all declare, one card each, a colour per run, the legend naming what
// differs between the runs, the y axis linear or log, and the figures and their points written out (PNG, CSV).
// `runIds` are the runs' folders (`Runs.selection`); the view reads them through `Compare` when they are set
// and lets go of them when it is destroyed. Esc, the "Runs" crumb and "All runs" say `back`.
FocusScope {
    id: root
    objectName: "compareView"

    property var runIds: []
    property Item prevItem
    property Item nextItem
    readonly property Item firstItem: header.firstLink ?? backButton
    readonly property Item lastItem: cards.count > 0 ? ((cards.itemAt(cards.count - 1) as ComparePlotCard)?.plotItem ?? pngButton) : pngButton
    readonly property bool overlayOpen: false
    readonly property alias body: body
    readonly property alias cards: cards
    // what a test reaches (see `tests/harness/compare.py`): the header and its buttons, the lines said
    readonly property alias header: header
    readonly property alias backButton: backButton
    readonly property alias exportPng: pngButton
    readonly property alias exportCsv: csvButton
    readonly property alias showFolder: showButton
    readonly property alias noteLine: noteLine
    readonly property alias loadingLine: loadingLine
    readonly property alias notesLine: notesLine
    readonly property alias nothingLine: nothingLine
    readonly property Item focused: Window.window ? Window.window.activeFocusItem : null
    readonly property int pad: Theme.space2
    // what the last export or refusal said (`told`: {done, action, problem or detail}, or {writing: true} until the
    // export ends; null for nothing; the
    // words are derived so a language switch re-words them), and whether there is a folder to show
    property var told: null
    readonly property string note: root.told === null ? ""
        : root.told.writing ? qsTr("Exporting…")
        : root.told.done ? RunWords.done(root.told.action, root.told.detail)
        : Messages.refusal(root.told.action, root.told.problem)
    readonly property bool noteIsDone: root.told !== null && (root.told.done || root.told.writing === true)
    property bool exported: false
    signal back

    function focusMain(reason) {
        pngButton.forceActiveFocus(reason ?? Qt.TabFocusReason)
        return true
    }

    function open() {
        root.told = null
        root.exported = false
        if (root.shownIds.length > 0)
            Compare.open(root.shownIds)
        else
            Compare.close()
    }
    // Out of sight (left, or another section shown) the plots are let go and a read still going is
    // stopped; back in sight the runs are read again.
    readonly property var shownIds: root.visible ? root.runIds : []
    onShownIdsChanged: root.open()
    Component.onCompleted: root.open()
    Component.onDestruction: Compare.close()
    Keys.onEscapePressed: event => {
        root.back()
        event.accepted = true
    }
    Keys.onTabPressed: event => {
        const next = root.focused ? root.focused.nextItemInFocusChain(true) : null
        if (root.nextItem && next && !Tree.holds(root, next)) {
            root.nextItem.forceActiveFocus(Qt.TabFocusReason)
            event.accepted = true
        }
    }
    Keys.onBacktabPressed: event => {
        const before = root.focused ? root.focused.nextItemInFocusChain(false) : null
        if (root.prevItem && before && !Tree.holds(root, before)) {
            root.prevItem.forceActiveFocus(Qt.TabFocusReason)
            event.accepted = true
        }
    }

    Connections {
        target: Compare
        function onRefusedProblem(action, problem) {
            root.told = { done: false, action: action, problem: problem }
        }
        function onDone(action, detail) {
            if (action === "exportPng" || action === "exportCsv") {
                root.told = { done: true, action: action, detail: detail }
                root.exported = true
            }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        AppContentHeader {
            id: header
                    prevItem: root.prevItem
            nextItem: backButton
            linkedCrumbs: [0]
            onCrumbPicked: root.back()
            crumbs: [qsTr("Runs"), qsTr("Compare · %1 runs").arg(Compare.count)]
            title: qsTr("Compare runs")
            subtitle: Compare.runs.join(", ")
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space5

            AppButton {
                id: backButton
                text: qsTr("All runs")
                iconName: "arrow-left"
                large: true
                keys: [KeyLabels.esc]
                KeyNavigation.backtab: header.lastLink ?? root.prevItem
                onClicked: root.back()
            }
        }
        RowLayout {
            spacing: Theme.space2
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space3

            AppButton {
                id: pngButton
                // the last item while there is no plot: Settings (whose backtab it is then) would keep
                // its own Tab link on it for good
                KeyNavigation.tab: cards.count > 0 ? null : root.nextItem
                text: qsTr("Export PNG")
                iconName: "external-link"
                small: true
                enabled: Compare.shared > 0
                onClicked: {
                    root.told = { writing: true }
                    Compare.exportPng("")
                }
            }
            AppButton {
                id: csvButton
                text: qsTr("Export CSV")
                iconName: "external-link"
                small: true
                enabled: Compare.shared > 0
                onClicked: {
                    root.told = { writing: true }
                    Compare.exportCsv("")
                }
            }
            AppButton {
                id: showButton
                text: qsTr("Show folder")
                iconName: "folder"
                small: true
                enabled: root.exported
                onClicked: Compare.show("")
            }
            Item {
                Layout.fillWidth: true
            }
        }
        // on a line of its own and wrapped, so a long sentence is read whole and the buttons keep their room
        AppLabel {
            id: noteLine
            text: root.note
            visible: root.note !== ""
            role: "detail"
            color: root.noteIsDone ? Theme.textSecondary : Theme.danger
            wrapMode: Text.Wrap
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.bottomMargin: Theme.space3
        }
        AppScroller {
            id: body
            contentHeight: column.height + column.y * 2
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: -root.pad
            Layout.rightMargin: -root.pad

            ColumnLayout {
                id: column
                x: root.pad
                y: root.pad
                width: body.width - root.pad * 2
                spacing: Theme.gridGap

                AppLabel {
                    id: loadingLine
                    visible: Compare.loading
                    text: qsTr("Reading the runs…")
                    role: "muted"
                }
                AppLabel {
                    id: notesLine
                    visible: Compare.notes.length > 0
                    text: Compare.notes.map(note => RunWords.compareNote(note)).join(" ")
                    role: "muted"
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                }
                AppLabel {
                    id: nothingLine
                    visible: !Compare.loading && Compare.count > 0 && Compare.shared === 0
                    text: qsTr("These runs have no plot in common.")
                    role: "muted"
                }
                Repeater {
                    id: cards
                    model: Compare.plots

                    ComparePlotCard {
                        required property var modelData
                        entry: modelData
                        windowHeight: root.Window.window ? root.Window.window.height : root.height
                        viewHeight: body.height - column.y * 2
                    }
                }
            }
        }
    }
}
