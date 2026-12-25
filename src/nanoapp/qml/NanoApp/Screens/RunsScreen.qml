pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The runs of the project: the list, newest first, and one run opened. Shows what `Runs` says and passes typed or
// clicked things back; the words of every code are in `RunWords`.
FocusScope {
    id: root
    objectName: "runsScreen"

    // Tab order across the frame: Tab goes on from the last stop, Shift+Tab to the first.
    property Item prevItem
    property Item nextItem
    readonly property bool opened: Runs.opened.folder !== undefined
    // The runs side by side (C on a selection of two or more); empty when no comparison is open.
    property var compareIds: []
    readonly property bool comparing: root.compareIds.length > 0
    readonly property bool loading: Runs.loading && Runs.rows.length === 0
    readonly property bool noRuns: !Runs.loading && Runs.total === 0
    readonly property bool nothingFound: !Runs.loading && Runs.total > 0 && Runs.rows.length === 0
    readonly property bool showList: Runs.rows.length > 0
    readonly property alias table: runsTable.table
    readonly property alias columnFrame: columnFrame
    readonly property alias list: runsTable.list
    readonly property alias findField: toolbar.find
    readonly property alias view: view
    readonly property alias compareView: compareView
    readonly property alias rowMenu: dialogs.rowMenu
    readonly property var current: runsTable.current
    // All projects: the Project column is its widest name or its header word, at most a share of the row.
    readonly property bool all: Runs.scope === "all"
    readonly property int selectedCount: Runs.selection.length
    readonly property bool overlayOpen: dialogs.overlayOpen || view.overlayOpen
    readonly property alias editSheet: dialogs.editSheet
    readonly property alias moveSheet: dialogs.moveSheet
    readonly property alias analyseSheet: dialogs.analyseSheet
    readonly property alias analyseForm: dialogs.analyseForm
    readonly property alias scopeSwitch: toolbar.scopeSwitch
    readonly property alias messageBox: messageBox
    readonly property alias listPage: listPage
    readonly property alias header: toolbar.header
    readonly property alias exportListButton: toolbar.exportButton
    readonly property alias compareButton: toolbar.compareButton
    readonly property alias mainButton: toolbar.mainButton
    readonly property Item columns: runsTable.columns
    readonly property alias tablePage: runsTable
    readonly property alias loadingLine: loadingLine
    readonly property alias noRunsState: noRunsState
    readonly property alias nothingFoundState: nothingFoundState
    readonly property alias clearButton: clearButton
    readonly property alias trashDialog: dialogs.trash
    readonly property alias listExportMenu: dialogs.exportMenu
    readonly property Item firstItem: root.comparing ? compareView.firstItem : root.opened ? view.firstItem : toolbar.header.firstLink ?? (toolbar.exportButton.enabled ? toolbar.exportButton : toolbar.find)
    readonly property Item lastItem: root.comparing ? compareView.lastItem : root.opened ? view.lastItem : root.showList ? runsTable.table : root.nothingFound ? clearButton : root.noRuns ? experimentsButton : toolbar.find
    // The newest run's stamp, kept while a filter hides it.
    property string lastStamp
    // What the last action said: a refusal, or what was exported (and the folder "Show" shows).
    property string message
    // A refusal of the Analyse form kept as data (null: none), so its words follow the language; it shows
    // in place of `message` until another message comes.
    property var saidMessage: null
    readonly property string messageText: root.saidMessage !== null ? AnalyseWords.say(root.saidMessage) : root.message
    onMessageChanged: if (root.message !== "") root.saidMessage = null
    property bool messageIsDone: false
    property string messageFolder
    // An export asked from a row of the list: the run is opened, exported, and left again.
    property string pendingExport
    // What the status line says; Esc, F3 and the sections are the window's keys, the others this screen's.
    readonly property var hints: root.keys.hints
    // The window's keys, to name them in `keys`.
    property var windowActions
    // Where the focus is (a hint for the tests): "view" when a run is opened, else "list".
    signal enterSidebar
    signal goTo(string section)

    readonly property string subtitle: {
    if (root.selectedCount > 1)
        return qsTr("%n selected", "", root.selectedCount)
    if (Runs.total === 0)
            return Runs.loading ? qsTr("Reading the runs…") : qsTr("No runs yet")
        if (Runs.filter.trim() !== "")
            return qsTr("%1 of %n run(s)", "", Runs.total).arg(Runs.rows.length)
        return root.lastStamp !== "" ? qsTr("%n run(s) · last %1", "", Runs.total).arg(Format.longWhen(root.lastStamp, Language.language))
            : RunWords.runsText(Runs.total)
    }

    function open(index) {
        const row = Runs.rows[index]
        if (row && root.selectedCount < 2)
            Runs.open(row.folder)
    }

    function select(folder) {
        runsTable.select(folder)
    }

    // The selection follows the run by folder; the stamp of the newest run is kept.
    function reselect() {
        runsTable.reselect()
        if (Runs.filter === "" && Runs.rows.length > 0)
            root.lastStamp = Runs.rows[0].when
        else if (Runs.total === 0)
            root.lastStamp = ""
    }

    // The runs an action on the selection takes: the selected ones, else the run the list stands on.
    function chosenFolders() {
        if (Runs.selection.length > 0)
            return Runs.selection
        const row = Runs.rows[root.list.currentIndex]
        return row ? [row.folder] : []
    }

    function clearFilter() {
        toolbar.find.text = ""
    }

    function focusFind() {
        if (toolbar.find.visible)
            toolbar.find.field.forceActiveFocus(Qt.ShortcutFocusReason)
    }

    function focusMain(reason) {
        const how = reason ?? Qt.TabFocusReason
        if (root.comparing) {
            compareView.focusMain(how)
            return true
        }
        if (root.opened)
            return view.focusMain(how)
        if (root.showList) {
            root.table.forceActiveFocus(how)
        } else if (root.nothingFound) {
            toolbar.find.field.forceActiveFocus(how)
        } else if (root.noRuns) {
            experimentsButton.forceActiveFocus(how)
        } else {
            return false
        }
        return true
    }

    // Esc: from a run to the list, then a filter off; false when the screen has no step back (the project is left).
    function back() {
        if (root.comparing) {
            root.compareIds = []
            return true
        }
        if (root.opened) {
            root.leaving = true // until it is left, or its notes are refused
            view.commit()
            Runs.close()
            return true
        }
        if (root.selectedCount > 0) {
            Runs.clearSelection()
            return true
        }
        if (Runs.filter !== "" || toolbar.find.text !== "") {
            root.clearFilter()
            root.focusMain()
            return true
        }
        return false
    }

    function leftOpened() {
        if (!root.visible)
            return
        Qt.callLater(root.focusMain)
    }

    onOpenedChanged: {
        root.leaving = false
        root.leftOpened()
    }
    // Esc was pressed while the notes were on their way: what was typed meanwhile is saved too, then the run is left.
    property bool leaving: false
    // C: the selected runs side by side; the view is left by its own back.
    function askCompare() {
        if (Runs.selection.length < 2 || dialogs.refuseGoing(Runs.selection))
            return
        root.compareIds = Runs.selection.slice()
        Qt.callLater(root.focusMain)
    }
    onComparingChanged: if (!root.comparing) root.leftOpened()
    Connections {
        target: Shell
        function onProjectChanged() {
            root.compareIds = [] // the runs of the project that was left
        }
    }
    // A list that arrives (or empties) while nothing of this screen holds the focus: the screen takes it.
    function keepFocus() {
        const item = Window.window ? Window.window.activeFocusItem : null
        let inside = false
        for (let found = item; found && item !== root; found = found.parent) {
            if (found === listPage)
                inside = true
        }
        if (root.visible && !root.opened && !root.comparing && !inside)
            root.focusMain()
    }
    onShowListChanged: Qt.callLater(root.keepFocus)
    onNoRunsChanged: Qt.callLater(root.keepFocus)
    onNothingFoundChanged: Qt.callLater(root.keepFocus)
    onVisibleChanged: if (!visible) root.pendingExport = ""

    // The experiment of a run is gone: the page that would show the refusal is not there.
    Connections {
        target: Run
        function onRefusedProblem(action, problem) {
            if (action === "useParameters") {
                root.message = Messages.refusal(action, problem)
                root.messageIsDone = false
            }
        }
    }
    Connections {
        target: Runs
        function onRowsChanged() { root.reselect() }
        function onFilterChanged() { if (toolbar.find.text !== Runs.filter) toolbar.find.text = Runs.filter }
        function onRefusedProblem(action, problem) {
            root.pendingExport = ""
            root.leaving = false
            // the sheets of a change say their refusals themselves
            if ((action === "edit" && dialogs.editSheet.opened) || (action === "move" && dialogs.moveSheet.opened))
                return
            root.message = Messages.refusal(action, problem)
            root.messageIsDone = false
        }
        function onDone(action, detail) {
            if (action === "open")
                root.leaving = false
            if (action === "setNotes" && root.leaving && root.opened && detail === Runs.opened.folder) {
                root.back()
            } else if (action === "open" && root.pendingExport !== "") {
                const kind = root.pendingExport
                root.pendingExport = ""
                root.exported = true
                Runs.export(kind)
            } else if (action === "export" || action === "exportList") {
                root.message = RunWords.done(action, detail)
                root.messageIsDone = true
                root.messageFolder = action === "export" ? Runs.opened.folder ?? "" : ""
                if (root.exported) {
                    root.exported = false
                    Runs.close()
                }
            }
        }
    }
    // An export that came from a row of the list: the run is closed again once it is written.
    property bool exported: false

    AppColumn {
        id: columnFrame
    }

    // The column's width and place come from `columnFrame`: a share of the area right of the side bar.
    ColumnLayout {
        spacing: 0
        x: columnFrame.columnX
        y: Theme.contentPadding
        width: columnFrame.columnWidth
        height: root.height - Theme.contentPadding

        AppMessage {
            id: messageBox
            objectName: "runsMessage"
            visible: root.messageText !== ""
            tone: root.messageIsDone ? "success" : "error"
            text: root.messageText
            closeLabel: qsTr("Close")
            actionLabel: root.messageIsDone && root.messageFolder !== "" ? qsTr("Show") : ""
            onAction: Runs.show(root.messageFolder)
            onClosed: {
                root.message = ""
                root.saidMessage = null
            }
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space3
        }
        // The list.
        ColumnLayout {
            id: listPage
            visible: !root.opened && !root.comparing
            spacing: 0
            Layout.fillWidth: true
            Layout.fillHeight: true

            RunsToolbar {
                id: toolbar
                prevItem: root.prevItem
                subtitle: root.subtitle
                showList: root.showList
                noRuns: root.noRuns
                selectedCount: root.selectedCount
                hasRun: root.current !== undefined
                Layout.minimumWidth: 0
                Layout.fillWidth: true
                onGoTo: section => root.goTo(section)
                onOpenRequested: root.open(root.list.currentIndex)
                onCompareRequested: root.askCompare()
                onExportRequested: button => dialogs.exportMenu.openAt(button, Qt.point(0, button.height))
                onFocusMainRequested: root.focusMain()
                onTableRequested: root.table.forceActiveFocus(Qt.TabFocusReason)
            }
            AppStateDot {
                id: loadingLine
                visible: root.loading
                quiet: true
                status: "busy"
                text: qsTr("Reading the runs…")
                Layout.fillWidth: true
            }
            AppEmptyState {
                id: noRunsState
            objectName: "noRuns"
                visible: root.noRuns
                iconName: "list"
                title: qsTr("No runs yet")
                text: qsTr("The runs made in this project will be listed here.")
                Layout.fillWidth: true
                Layout.fillHeight: true

                AppButton {
                    id: experimentsButton
                    objectName: "experimentsButton"
                    text: qsTr("Experiments")
                    variant: "accent"
                    keys: [KeyLabels.enter]
                    KeyNavigation.tab: root.nextItem
                    onClicked: Shell.setSection("experiments")  // lint-ok: a code or a format, not shown
                }
            }
            AppEmptyState {
                id: nothingFoundState
            objectName: "nothingFound"
                visible: root.nothingFound
                iconName: "search"
                title: qsTr("No run matches")
                text: qsTr("No run matches “%1”.").arg(toolbar.find.text.trim())
                Layout.fillWidth: true
                Layout.fillHeight: true

                AppButton {
                    id: clearButton
                    objectName: "clearFilter"
                    text: qsTr("Clear the filter")
                    KeyNavigation.tab: root.nextItem
                    onClicked: {
                        root.clearFilter()
                        root.focusMain()
                    }
                }
            }
            RunsTable {
                id: runsTable
                visible: root.showList
                all: root.all
                selectedCount: root.selectedCount
                nextItem: root.nextItem
                onOpenRequested: index => root.open(index)
                onEditRequested: row => dialogs.askEdit(row)
                onTrashRequested: index => dialogs.askTrash(Runs.selection.length > 0 ? Runs.selection : dialogs.targetsOf(index))
                onMenuRequested: (index, where) => dialogs.openMenu(index, runsTable.itemAt(index), where)
                onEnterSidebar: root.enterSidebar()
            }
            Item {
                visible: root.loading
                Layout.fillHeight: true
            }
        }
        CompareView {
            id: compareView
            visible: root.comparing
            runIds: root.compareIds
            prevItem: root.prevItem
            nextItem: root.nextItem
            Layout.fillWidth: true
            Layout.fillHeight: true
            onBack: root.compareIds = []
        }
        RunView {
            id: view
            visible: root.opened
            prevItem: root.prevItem
            nextItem: root.nextItem
            Layout.fillWidth: true
            Layout.fillHeight: true
            onBack: root.back()
            onEnterSidebar: root.enterSidebar()
            onEditRequested: dialogs.askEdit(null, view.details.notesField.text)
            onMoveRequested: dialogs.askMove([Runs.opened.folder], [Runs.opened.project])
        onAnalyseRequested: dialogs.askAnalyse([Runs.opened.folder])
                onTrashRequested: dialogs.trashOne(Runs.opened.folder, view.crumbName)
        }
    }

    // The names of the columns are the ones of AppRunRow; the keys of Tab, Home and the like are the table's.
    // The keys of the screen (the footer tells them): A switches the scope when no field has the focus (a
    // field takes the letter as its own), Shift+A analyses, C compares; in an open run Ctrl+E exports, F2
    // asks for the details and Shift+A for the analysis; Alt+1 .. Alt+9 choose a plot from anywhere in the
    // view, the notes field too (which would type the digit).
    readonly property AppActions keys: AppActions {
        objectName: "runsActions"
        inherit: root.windowActions
        readonly property bool onList: !root.opened && !root.comparing
        readonly property bool inView: root.opened && view.hasFocus
        actions: [
            { id: "scope", key: "A", label: qsTr("all projects"), enabled: onList, run: () => { Runs.scope = root.all ? "project" : "all" } }, // lint-ok: keys and ids, not shown: A, all, project, scope
            { id: "analyse", key: "Shift+A", label: qsTr("analyse"), enabled: onList, run: () => dialogs.askAnalyse(root.chosenFolders(), Qt.Key_A) }, // lint-ok: keys and ids, not shown: Shift+A, analyse
            { id: "compare", key: "C", label: qsTr("compare"), enabled: onList && Runs.selection.length > 1, shown: onList, run: () => root.askCompare() }, // lint-ok: keys and ids, not shown: C, compare
            { id: "export", key: "Ctrl+E", label: qsTr("export"), enabled: inView, shown: root.opened, run: () => view.openExport() }, // lint-ok: keys and ids, not shown: Ctrl+E, export
            { id: "edit-run", key: "F2", silent: true, enabled: inView && !view.going, run: () => view.editRequested() }, // lint-ok: an action id and a key, not shown
            { id: "analyse-run", key: "Shift+A", silent: true, enabled: inView && !view.going, run: () => view.analyseRequested() } // lint-ok: an action id and a key, not shown
        ].concat(Array.from({ length: 9 }, (_, index) => ({
            id: "plot-" + (index + 1), key: "Alt+" + (index + 1), silent: true, global: true, // lint-ok: an action id and a key, not shown
            enabled: view.visible && Runs.plots.length > 1, run: () => view.choosePlot(index)
        })))
        set: root.comparing ? "comparing" : root.opened ? "opened" : root.showList ? "list" : "none" // lint-ok: names, not shown
        sets: ({
            "comparing": [{ ids: ["back"], label: qsTr("back") }, { ids: ["section-1", "section-2", "section-3"], label: qsTr("sections") }], // lint-ok: keys and ids, not shown: comparing, section-1, section-2, section-3
            "opened": [{ ids: ["back"], label: qsTr("back") }, "export", { ids: ["section-1", "section-2", "section-3"], label: qsTr("sections") }], // lint-ok: keys and ids, not shown: export, opened, section-1, section-2, section-3
            "list": [ // lint-ok: a name, not shown
                { keys: [KeyLabels.enter], label: qsTr("open"), by: true },
                { ids: ["find-runs"], label: qsTr("filter") },
                "scope", "analyse", "compare", // lint-ok: action ids, not shown
                { keys: [KeyLabels.del], label: qsTr("move to trash"), by: true },
                { ids: ["section-1", "section-2", "section-3"], label: qsTr("sections") } // lint-ok: keys and ids, not shown: section-1, section-2, section-3
            ],
            "none": [{ ids: ["find-runs"], label: qsTr("filter") }, { ids: ["section-1", "section-2", "section-3"], label: qsTr("sections") }] // lint-ok: keys and ids, not shown: none, section-1, section-2, section-3
        })
    }
    Keys.onPressed: event => { event.accepted = root.keys.handle(event) }

    Keys.onTabPressed: event => {
    const focused = Window.window ? Window.window.activeFocusItem : null
        const next = focused ? focused.nextItemInFocusChain(true) : null
        if (root.nextItem && next && !listPage.contains(listPage.mapFromItem(next, 0, 0)) && !view.contains(view.mapFromItem(next, 0, 0))) {
            root.nextItem.forceActiveFocus(Qt.TabFocusReason)
            event.accepted = true
        }
    }

    RunsDialogs {
        id: dialogs
        onNotice: text => {
            root.saidMessage = null
            root.message = text
            root.messageIsDone = false
        }
        onAnalysisRefused: said => {
            root.message = ""
            root.saidMessage = said
            root.messageIsDone = false
        }
        onCompareRequested: root.askCompare()
        onExportChosen: (kind, folder) => {
            root.pendingExport = kind
            Runs.open(folder)
        }
        onAnalysisOpened: folder => {
                root.compareIds = [] // a Compare left open would show under the result
                Runs.openLinked(folder) // saved in the project of the first run read, not always this one
                root.goTo("runs") // lint-ok: a section code, not shown
        }
    }
}
