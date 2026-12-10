pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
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
    readonly property alias table: table
    readonly property alias list: list
    readonly property alias findField: find
    readonly property alias view: view
    readonly property alias compareView: compareView
    readonly property alias rowMenu: rowMenu
    readonly property var current: Runs.rows[list.currentIndex]
    // Columns of the list: a row's own width, or the header word when that is wider (never elided).
    readonly property int nameColumn: Math.max(probe.nameBase, nameHead.wanted)
    readonly property int sampleColumn: Math.max(probe.sampleBase, sampleHead.wanted)
    readonly property int pointsColumn: Math.max(probe.pointsBase, pointsHead.wanted)
    readonly property int durationColumn: Math.max(probe.durationBase, durationHead.wanted)
    readonly property int experimentMinWidth: Math.ceil(experimentHead.wanted)
    // All projects: the Project column is its widest name or its header word, at most a share of the row.
    readonly property bool all: Runs.scope === "all"
    readonly property int projectMinWidth: Math.ceil(projectWord.implicitWidth)
    readonly property int projectWant: Math.min(Math.max(Math.ceil(projectProbe.implicitWidth), root.projectMinWidth), Theme.space7 * 4)
readonly property real projectColumn: root.all ? probe.projectColumn : 0
    readonly property var projectKinds: distinct(Runs.rows, row => row.project)
    readonly property int selectedCount: Runs.selection.length
    // The columns that depend on the room: those of the probe row below, which has the width of the list
    // and the widest ending and experiment of the rows, so the header and every row agree.
    readonly property real endingColumn: probe.endingColumn
    readonly property real experimentColumn: probe.experimentColumn
    // One row for each kind of ending and each experiment: what the two probes below measure.
    readonly property var endingKinds: distinct(Runs.rows, row => row.ending + "|" + row.tags.join(","))
    readonly property var experimentKinds: distinct(Runs.rows, row => row.kind + "|" + row.experiment)
    readonly property int parametersMinWidth: Math.ceil(parametersHead.wanted)
    readonly property bool overlayOpen: rowMenu.opened || exportMenu.opened || trash.opened || editSheet.opened || moveSheet.opened || analyseSheet.opened || analyseForm.opened || view.overlayOpen
    readonly property alias editSheet: editSheet
    readonly property alias moveSheet: moveSheet
    readonly property alias analyseSheet: analyseSheet
    readonly property alias analyseForm: analyseForm
    readonly property alias scopeSwitch: scopeSwitch
    readonly property Item firstItem: root.comparing ? compareView.firstItem : root.opened ? view.firstItem : header.firstLink ?? (exportButton.enabled ? exportButton : find)
    readonly property Item lastItem: root.comparing ? compareView.lastItem : root.opened ? view.lastItem : root.showList ? table : root.nothingFound ? clearButton : root.noRuns ? experimentsButton : find
    // The run the list's selection follows through changes of the list (by its folder).
    property string currentFolder
    // Where the selection was: a list that is read again starts at the top, so this is what it goes back to.
    property int keptIndex: 0
    // The newest run's stamp, kept while a filter hides it.
    property string lastStamp
    // What the last action said: a refusal, or what was exported (and the folder "Show" shows).
    property string message
    property bool messageIsDone: false
    property string messageFolder
    // An export asked from a row of the list: the run is opened, exported, and left again.
    property string pendingExport
    readonly property string goingReason: qsTr("A run is going")
    // What the status line says; Esc, F3 and the sections are the window's keys, the others this screen's.
    readonly property var hints: keys.hints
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

    function rowLabel(row) {
        return row.name !== "" ? row.name : row.experiment
    }

    function open(index) {
        const row = Runs.rows[index]
        if (row && root.selectedCount < 2)
            Runs.open(row.folder)
    }

    function select(folder) {
        const index = Runs.rows.findIndex(row => row.folder === folder)
        if (index >= 0) {
            root.currentFolder = folder
            root.keptIndex = index
            list.currentIndex = index
        }
    }

    // The selection follows the run by its folder; else its neighbour, never past the end.
    function reselect() {
        const index = Runs.rows.findIndex(row => row.folder === root.currentFolder)
        if (index >= 0)
            list.currentIndex = index
        else
            list.currentIndex = Math.max(0, Math.min(root.keptIndex, Runs.rows.length - 1))
        root.keptIndex = list.currentIndex
        if (Runs.filter === "" && Runs.rows.length > 0)
            root.lastStamp = Runs.rows[0].when
        else if (Runs.total === 0)
            root.lastStamp = ""
    }

    // The runs an action on the row at `index` acts on: the selection when the row is in it, else the row alone.
    function targetsOf(index) {
        const row = Runs.rows[index]
        if (!row)
            return []
        return Runs.selection.includes(row.folder) ? Runs.selection : [row.folder]
    }

    // The trash dialog for `folders`; a run that is going is refused before any dialog.
    function askTrash(folders) {
        const row = Runs.rows.find(one => one.folder === folders[0])
        if (!row || root.refuseGoing(folders))
            return
        trash.folders = folders
        trash.label = root.rowLabel(row)
        trash.open()
    }

    // Says so (as the menu's reason) and returns true when one of `folders` is going.
    function refuseGoing(folders) {
        if (!root.going(folders))
            return false
        root.message = root.goingReason
        root.messageIsDone = false
        return true
    }

    // The runs an action on the selection takes: the selected ones, else the run the list stands on.
    function chosenFolders() {
        if (Runs.selection.length > 0)
            return Runs.selection
        const row = Runs.rows[list.currentIndex]
        return row ? [row.folder] : []
    }

    // The Analyse sheet for `folders` (a run going has no table to read yet).
    function askAnalyse(folders, key) {
        if (folders.length === 0 || root.refuseGoing(folders))
            return
        analyseSheet.heldKey = key ?? 0
        analyseSheet.ask(folders)
    }

    function askMove(folders, projects) {
        if (root.refuseGoing(folders))
            return
        const own = projects ?? []
        if (projects === undefined) {
            for (const row of Runs.rows) {
                if (folders.includes(row.folder) && !own.includes(row.project))
                    own.push(row.project)
            }
        }
        moveSheet.ask(folders, own)
    }

    // The sheet of a run's details: from a list row (`row`, its run is not opened) or from the opened run's page.
    function askEdit(row) {
        if (row)
            editSheet.editRow(row)
        else
            editSheet.edit(Runs.opened.folder, Runs.opened.name ?? "", Runs.opened.sample ?? "", Runs.opened.notes ?? "")
    }

    // A click on a row: one, Ctrl (⌘) adds or takes away, Shift extends from where the last one was.
    function clicked(folder, before, modifiers) {
        if (modifiers & Qt.ShiftModifier) {
            if (Runs.selection.length === 0 && before !== "")
                Runs.select(before)
            Runs.extendTo(folder)
        } else if (modifiers & Qt.ControlModifier) {
            if (Runs.selection.length === 0 && before !== "" && before !== folder)
                Runs.select(before)
            Runs.toggle(folder)
        } else {
            Runs.select(folder)
        }
    }

    // Whether any of the rows named is still being measured.
    function going(folders) {
        return Runs.rows.some(row => folders.includes(row.folder) && row.ending === "running")
    }

    // The entries of the menu of the row at `index`: what acts on one run (Open, Use these parameters, Edit details, the exports, Show) is off
    // with several chosen; Move and the trash take the selection; an entry that cannot is off with the reason.
    function menuFor(index, selection, rows, offers) {
        const row = rows[index]
        const chosen = !row ? [] : selection.includes(row.folder) ? selection : [row.folder]
        const several = chosen.length > 1
        const busy = rows.some(one => chosen.includes(one.folder) && one.ending === "running")
        const one = qsTr("Choose one run")
        const run = root.goingReason
        const blocked = !several && !!row && Runs.useBlocked(row.folder)  // `offers` is only here so the entries follow it
        return [
            { id: "open", text: qsTr("Open"), keys: [KeyLabels.enter], off: several, reason: several ? one : "", iconName: "folder-open" },  // lint-ok: the id open of a menu entry, not shown
            { id: "use", text: qsTr("Use these parameters"), off: several || blocked, reason: several ? one : blocked ? qsTr("Not in this project") : "", iconName: "flask-conical" },  // lint-ok: the id use of a menu entry, not shown
            { id: "analyse", text: qsTr("Analyse…"), keys: [KeyLabels.shiftA], off: busy, reason: busy ? run : "", iconName: "chart-line" }, // lint-ok: id analyse menu entry, not shown
            { id: "compare", text: qsTr("Compare"), keys: ["C"], off: !several || busy, reason: !several ? qsTr("Choose two or more runs") : busy ? run : "" }, // lint-ok: id compare menu entry, not shown
        { id: "edit", text: qsTr("Edit details…"), keys: [KeyLabels.f2], off: several || busy, reason: several ? one : busy ? run : "", iconName: "pencil" },  // lint-ok: the id edit of a menu entry, not shown
            { id: "move", text: qsTr("Move to project…"), off: busy, reason: busy ? run : "", iconName: "folder" },  // lint-ok: the id move of a menu entry, not shown
            { separator: true },
            { id: "csv", text: qsTr("Export as CSV"), off: several, reason: several ? one : "", iconName: "external-link" },  // lint-ok: the id csv of a menu entry, not shown
            { id: "feather", text: qsTr("Export as Feather"), off: several, reason: several ? one : "", iconName: "external-link" },  // lint-ok: the id feather of a menu entry, not shown
            { id: "png", text: qsTr("Export as PNG"), off: several, reason: several ? one : "", iconName: "external-link" },  // lint-ok: the id png of a menu entry, not shown
            { id: "show", text: qsTr("Show in the file manager"), off: several, reason: several ? one : "", iconName: "folder" }, // lint-ok: the id of a menu entry, not shown
            { separator: true },
            { id: "trash", text: qsTr("Move to the trash"), keys: [KeyLabels.del], danger: true, off: busy, reason: busy ? run : "", iconName: "trash-2" },  // lint-ok: the id trash of a menu entry, not shown
            { note: true, text: qsTr("Goes to the system trash. Nothing is deleted.") }
        ]
    }

    function openMenu(index, where) {
        const row = Runs.rows[index]
        const item = list.itemAtIndex(index)
        if (!row || !item)
            return
        if (!Runs.selection.includes(row.folder))
            Runs.select(row.folder)
        root.menuIndex = index
        rowMenu.openAt(item, where)
    }
    property int menuIndex: -1

    function runMenu(id) {
        const row = Runs.rows[root.menuIndex]
        if (!row)
            return
        if (id === "open") {
            Runs.open(row.folder)
        } else if (id === "use") {
            Runs.useParameters(row.folder)
        } else if (id === "edit") {
            root.askEdit(row)
        } else if (id === "analyse") {
            root.askAnalyse(root.targetsOf(root.menuIndex))
        } else if (id === "compare") {
            root.askCompare()
        } else if (id === "move") {
            root.askMove(root.targetsOf(root.menuIndex))
        } else if (id === "show") {
            Runs.show(row.folder)
        } else if (id === "trash") {
            root.askTrash(root.targetsOf(root.menuIndex))
        } else {
            root.pendingExport = id
            Runs.open(row.folder)
        }
    }

    function clearFilter() {
        find.text = ""
    }

    function focusFind() {
        if (find.visible)
            find.field.forceActiveFocus(Qt.ShortcutFocusReason)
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
            table.forceActiveFocus(how)
        } else if (root.nothingFound) {
            find.field.forceActiveFocus(how)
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
            view.commit()
            Runs.close()
            return true
        }
        if (root.selectedCount > 0) {
            Runs.clearSelection()
            return true
        }
        if (Runs.filter !== "" || find.text !== "") {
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

    onOpenedChanged: root.leftOpened()
    // C: the selected runs side by side; the view is left by its own back.
    function askCompare() {
        if (Runs.selection.length < 2 || root.refuseGoing(Runs.selection))
            return
        root.compareIds = Runs.selection.slice()
        Qt.callLater(root.focusMain)
    }
    onComparingChanged: if (!root.comparing) root.leftOpened()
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
    // Use these parameters on an analysis result: the Analyse form of its analysis, on the runs it read.
    Connections {
        target: Runs
        function onAnalysisWanted(ref, folders, values) {
            if (!analyseForm.show(ref, folders, null, false, values)) {
                root.message = analyseForm.error
                root.messageIsDone = false
            }
        }
    }
    // The experiment of a run is gone: the page that would show the refusal is not there.
    Connections {
        target: Run
        function onRefused(action, code, detail) {
            if (action === "useParameters") {
                root.message = RunWords.refusal(action, code, detail)
                root.messageIsDone = false
            }
        }
    }
    Connections {
        target: Runs
        function onRowsChanged() { root.reselect() }
        function onFilterChanged() { if (find.text !== Runs.filter) find.text = Runs.filter }
        function onRefused(action, code, detail) {
            root.pendingExport = ""
            // the sheets of a change say their refusals themselves
            if ((action === "edit" && editSheet.opened) || (action === "move" && moveSheet.opened))
                return
            root.message = RunWords.refusal(action, code, detail)
            root.messageIsDone = false
        }
        function onDone(action, detail) {
            if (action === "open" && root.pendingExport !== "") {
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

    // The column is at most `contentMaxWidth` wide and centred in the area right of the side bar.
    ColumnLayout {
        spacing: 0
        x: Math.max(Theme.space6, (root.width - width) / 2)
        y: Theme.contentPadding
        width: Math.min(root.width - Theme.space6 * 2, Theme.contentMaxWidth)
        height: root.height - Theme.contentPadding

        AppMessage {
            objectName: "runsMessage"
            visible: root.message !== ""
            tone: root.messageIsDone ? "success" : "error"
            text: root.message
            closeLabel: qsTr("Close")
            actionLabel: root.messageIsDone && root.messageFolder !== "" ? qsTr("Show") : ""
            actionButton.objectName: "messageShow"
            onAction: Runs.show(root.messageFolder)
            onClosed: root.message = ""
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space3
        }
        // The list.
        ColumnLayout {
            id: listPage
            objectName: "runsList"
            visible: !root.opened && !root.comparing
            spacing: 0
            Layout.fillWidth: true
            Layout.fillHeight: true

            AppContentHeader {
                id: header
                objectName: "runsHeader"
                prevItem: root.prevItem
                nextItem: exportButton.enabled ? exportButton : find
                initials: Users.users.find(user => user.folder === Shell.user)?.initials ?? ""
                crumbs: [Shell.userName, Messages.projectCrumb(Shell.project)]
                linkedCrumbs: [0, 1]
                onCrumbPicked: index => index === 0 ? Bench.leave() : root.goTo("overview") // lint-ok: code, not shown
                title: qsTr("Runs")
                subtitle: root.subtitle
                Layout.fillWidth: true
                Layout.bottomMargin: Theme.space5

                AppButton {
                    id: exportButton
                    objectName: "exportListButton"
                    text: qsTr("Export the list")
                    iconName: "external-link"
                    large: true
                    enabled: root.showList
                    KeyNavigation.backtab: header.lastLink ?? root.prevItem
                    onClicked: exportMenu.openAt(exportButton, Qt.point(0, exportButton.height))
                }
                AppButton {
                    id: compareButton
                    objectName: "compareButton"
                    text: qsTr("Compare")
                    large: true
                    enabled: root.showList && Runs.selection.length > 1
                    onClicked: root.askCompare()
                }
                AppButton {
                    id: mainButton
                    objectName: "mainButton"
                    text: qsTr("Open")
                    variant: "accent"
                    large: true
                    enabled: root.current !== undefined && root.selectedCount < 2
                    keys: [KeyLabels.enter]
                    onClicked: root.open(list.currentIndex)
                }
            }
            RowLayout {
                spacing: Theme.space4
                Layout.fillWidth: true
                Layout.bottomMargin: Theme.space4

                AppSearchField {
                    id: find
                    objectName: "findField"
                    visible: !root.noRuns
                    field.objectName: "findInput"
                    field.maximumLength: 80
                    placeholderText: qsTr("Filter runs")
                    clearLabel: qsTr("Clear the filter")
                    keys: [KeyLabels.f3]
                    Layout.fillWidth: false
                    Layout.preferredWidth: Theme.findFieldWidth
                    onTextChanged: if (Runs.filter !== text) Runs.filter = text
                    onAccepted: root.focusMain()
                    Keys.onDownPressed: if (root.showList) table.forceActiveFocus(Qt.TabFocusReason)
                }
                AppSegmented {
                    id: scopeSwitch
                    objectName: "scopeSwitch"
                    label: qsTr("Runs of")
                    model: [
                        { value: "project", text: scopeThis.text },  // lint-ok: the value project of a choice, not shown
                        { value: "all", text: scopeAll.text }  // lint-ok: the value all of a choice, not shown
                    ]
                    currentValue: Runs.scope
                    onActivated: value => Runs.scope = value
                    // two equal halves, each wide enough for the longer word (never cut) and its room
                    Layout.preferredWidth: 2 * (Math.ceil(Math.max(scopeThis.implicitWidth, scopeAll.implicitWidth)) + Theme.space4 * 2) + padding * 2
                }
                Item {
                    Layout.fillWidth: true
                }
                AppLabel {
                visible: root.showList && Math.min(root.width - Theme.space6 * 2, Theme.contentMaxWidth) - Theme.findFieldWidth - scopeSwitch.width - Theme.space4 * 3 >= implicitWidth
                text: Runs.selection.length > 1 ? qsTr("Del moves the selected runs to the trash") : qsTr("Del moves the focused run to the trash")
                    color: Theme.textMuted
                    elide: Text.ElideLeft
                    Layout.maximumWidth: Math.max(0, listPage.width - Theme.findFieldWidth - scopeSwitch.width - Theme.space4 * 2)
                }
            }
            AppStateDot {
                objectName: "loadingLine"
                visible: root.loading
                quiet: true
                status: "busy"
                text: qsTr("Reading the runs…")
                Layout.fillWidth: true
            }
            AppEmptyState {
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
                objectName: "nothingFound"
                visible: root.nothingFound
                iconName: "search"
                title: qsTr("No run matches")
                text: qsTr("No run matches “%1”.").arg(find.text.trim())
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
            // The table: a header row of column names and the rows, virtualised.
            Rectangle {
                objectName: "runsTable"
                visible: root.showList
                radius: Theme.radiusLarge
                color: Theme.surfaceCard
                border.width: Theme.borderWidth
                border.color: Theme.divider
                clip: true
                Layout.fillWidth: true
                Layout.fillHeight: true

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: Theme.borderWidth
                    spacing: 0

                    RowLayout {
                        objectName: "runsColumns"
                        spacing: probe.columnGap
                        Layout.fillWidth: true
                        // its columns follow the width of the list, never the other way round
                        Layout.minimumWidth: 0
                        Layout.leftMargin: Theme.space4
                        Layout.rightMargin: Theme.space4
                        Layout.preferredHeight: Theme.controlHeight

                        component Column: AppLabel {
                            id: head
                            // the word as it is drawn, whatever width the layout gives it
                            readonly property real wanted: Math.ceil(metrics.advanceWidth)
                            TextMetrics {
                                id: metrics
                                font: head.font
                                text: head.text
                            }
                            role: "caps"
                            elide: Text.ElideRight
                        }

                        Column {
                            text: qsTr("When")
                            Layout.preferredWidth: probe.whenWidth
                            Layout.maximumWidth: probe.whenWidth
                        }
                        Column {
                            id: experimentHead
                            text: qsTr("Experiment")
                            Layout.preferredWidth: root.experimentColumn
                            Layout.maximumWidth: root.experimentColumn
                        }
                        Loader {
                            id: projectHead
                            active: root.all
                            visible: root.all
                            Layout.preferredWidth: root.projectColumn
                            Layout.maximumWidth: root.projectColumn
                            sourceComponent: Column {
                                text: qsTr("Project")
                                width: projectHead.width
                            }
                        }
                        Column {
                            id: nameHead
                            text: qsTr("Name")
                            Layout.preferredWidth: root.nameColumn
                            Layout.maximumWidth: root.nameColumn
                        }
                        Column {
                            id: sampleHead
                            text: qsTr("Sample")
                            Layout.preferredWidth: root.sampleColumn
                            Layout.maximumWidth: root.sampleColumn
                        }
                        Column {
                            id: parametersHead
                            visible: probe.parametersFit
                            text: qsTr("Parameters")
                            Layout.fillWidth: true
                            Layout.preferredWidth: 0
                            Layout.minimumWidth: root.parametersMinWidth
                        }
                        Item {
                            visible: !probe.parametersFit
                            Layout.fillWidth: true
                            Layout.preferredWidth: 0
                        }
                        Column {
                            id: pointsHead
                            text: qsTr("Points")
                            horizontalAlignment: Text.AlignRight
                            Layout.preferredWidth: root.pointsColumn
                            Layout.maximumWidth: root.pointsColumn
                        }
                        Column {
                            id: durationHead
                            text: qsTr("Time")
                            horizontalAlignment: Text.AlignRight
                            Layout.preferredWidth: root.durationColumn
                            Layout.maximumWidth: root.durationColumn
                        }
                        Column {
                            id: endingHead
                            text: qsTr("Ending")
                            Layout.preferredWidth: root.endingColumn
                            Layout.maximumWidth: root.endingColumn
                        }
                    }
                    Rectangle {
                        color: Theme.divider
                        Layout.fillWidth: true
                        Layout.preferredHeight: Theme.borderWidth
                    }
                    // One Tab stop that holds the focus; the rows are only drawn (like the cards of a grid).
                    Control {
                        id: table
                        objectName: "runTable"
                        focusPolicy: Qt.StrongFocus
                        activeFocusOnTab: true
                        padding: 0
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        KeyNavigation.tab: root.nextItem
                        Accessible.role: Accessible.List
                        Accessible.name: qsTr("Runs")

                        Keys.onPressed: event => {
                            if (event.modifiers & (Qt.AltModifier | Qt.MetaModifier)) {
                                event.accepted = false
                                return
                            }
                            const count = Runs.rows.length
                            const page = Math.max(1, Math.floor(list.height / Theme.controlHeightLarge) - 1)
                            const here = list.currentIndex
                            let to = here
                            event.accepted = true
                            if (event.key === Qt.Key_A && (event.modifiers & Qt.ControlModifier)) {
                                Runs.selectAll()
                                return
                            }
                            if (event.key === Qt.Key_F2) {
                                const row = Runs.rows[list.currentIndex]
                                if (row && root.selectedCount < 2 && row.ending !== "running")
                                    root.askEdit(row)
                                return
                            }
                            switch (event.key) {
                            case Qt.Key_Up:
                                to = here - 1
                                break
                            case Qt.Key_Down:
                                to = here + 1
                                break
                            case Qt.Key_PageUp:
                                to = here - page
                                break
                            case Qt.Key_PageDown:
                                to = here + page
                                break
                            case Qt.Key_Home:
                                to = 0
                                break
                            case Qt.Key_End:
                                to = count - 1
                                break
                            case Qt.Key_Left:
                                root.enterSidebar()
                                return
                            case Qt.Key_Return:
                            case Qt.Key_Enter:
                                root.open(here)
                                return
                            case Qt.Key_Delete:
                                root.askTrash(Runs.selection.length > 0 ? Runs.selection : root.targetsOf(here))
                                return
                            case Qt.Key_Menu:
                                root.menuForCurrent()
                                return
                            case Qt.Key_F10:
                                if (!(event.modifiers & Qt.ShiftModifier)) {
                                    event.accepted = false
                                    return
                                }
                                root.menuForCurrent()
                                return
                            default:
                                event.accepted = false
                                return
                            }
                            const from = Runs.rows[here]?.folder ?? ""
                            list.currentIndex = Math.max(0, Math.min(count - 1, to))
                            root.currentFolder = root.current?.folder ?? ""
                            root.keptIndex = list.currentIndex
                            // Shift extends the selection to the row; any other move of the cursor takes a selection along with it.
                            if (event.modifiers & Qt.ShiftModifier) {
                                if (Runs.selection.length === 0 && from !== "")
                                    Runs.select(from)
                                Runs.extendTo(root.currentFolder)
                            } else if (Runs.selection.length > 0) {
                                Runs.select(root.currentFolder)
                            }
                        }

                        ListView {
                            id: list
                            objectName: "runList"
                            anchors.fill: parent
                            clip: true
                            model: Runs.rows
                            currentIndex: 0
                            boundsBehavior: Flickable.StopAtBounds
                            highlightFollowsCurrentItem: false
                            ScrollBar.vertical: AppScrollBar {}
                            onCurrentIndexChanged: positionViewAtIndex(currentIndex, ListView.Contain)

                            delegate: AppRunRow {
                                id: row

                                required property var modelData
                                required property int index

                                objectName: "runRow"
                                width: list.width
                                when: Format.when(modelData.when, Language.language)
                                experiment: modelData.experiment
                                analysis: modelData.kind === "analysis"
                                showProject: root.all
                                projectName: modelData.project
                                projectWidth: root.projectColumn
                                projectMinWidth: root.projectColumn
parametersOn: probe.parametersFit
                                runName: modelData.name
                                sample: modelData.sample
                                parameters: RunWords.parameterSummary(modelData.values, Experiments.offers, modelData.experiment)
                                // the file has no count until the run ends: the one going says what the run bar says
                                points: String(modelData.ending === "running" && Run.busy ? (Run.progress >= 0 ? Run.doneCount : Run.points) : modelData.points)
                                nameWidth: root.nameColumn
                                sampleWidth: root.sampleColumn
                                pointsWidth: root.pointsColumn
                                durationWidth: root.durationColumn
                                experimentMinWidth: root.experimentMinWidth
                                endingNeed: probe.endingNeed
                                endingSingle: probe.endingSingle
                                experimentNeed: probe.experimentNeed
                                parametersMinWidth: root.parametersMinWidth
                                duration: modelData.duration
                                ending: modelData.ending === "running" ? "" : modelData.ending
                                endingText: RunWords.ending(modelData.ending === "running" ? "" : modelData.ending)
                                tags: RunWords.tags(modelData, Run.state)
                                focusPolicy: Qt.NoFocus
                                selected: root.selectedCount > 0 ? Runs.selection.includes(modelData.folder) : list.currentIndex === index
                                marked: root.selectedCount > 1 && selected
                                focusShown: table.visualFocus && list.currentIndex === index
                                hasMenu: true
                                menuLabel: qsTr("Run menu")
                                onClicked: {
                                    const before = root.currentFolder
                                    list.currentIndex = index
                                    root.currentFolder = modelData.folder
                                    root.keptIndex = index
                                    table.forceActiveFocus(Qt.MouseFocusReason)
                                    root.clicked(modelData.folder, before, row.clickModifiers)
                                }
                                onActivated: root.open(index)
                                onMenuRequested: where => {
                                    list.currentIndex = index
                                    table.forceActiveFocus(Qt.MouseFocusReason)
                                    root.openMenu(index, where)
                                }
                            }
                        }
                    }
                }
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
            onEditRequested: root.askEdit()
            onMoveRequested: root.askMove([Runs.opened.folder], [Runs.opened.project])
        onAnalyseRequested: root.askAnalyse([Runs.opened.folder])
            onTrashRequested: {
                trash.folders = [Runs.opened.folder]
                trash.label = view.crumbName
                trash.open()
            }
        }
    }
    function menuForCurrent() {
        const item = list.itemAtIndex(list.currentIndex)
        if (item)
            root.openMenu(list.currentIndex, Qt.point(item.width / 2, item.height))
    }

    function distinct(rows, key) {
        const seen = {}
        const found = []
        for (const row of rows) {
            const id = key(row)
            if (!seen[id]) {
                seen[id] = true
                found.push(row)
            }
        }
        return found
    }

    // Measure the widest ending and experiment of the list (a ColumnLayout is as wide as its widest child);
    // shown but with no size, so nothing is drawn.
    Item {
        width: 0
        height: 0
        clip: true

        ColumnLayout {
            id: endingProbe

            Repeater {
                model: root.endingKinds

                AppRunRow.Ending {
                    required property var modelData

                    probe: true
                    Layout.preferredWidth: need
                    ending: modelData.ending === "running" ? "" : modelData.ending
                    endingText: RunWords.ending(modelData.ending === "running" ? "" : modelData.ending)
                    tags: RunWords.tags(modelData, Run.state)
                }
            }
        }
        ColumnLayout {
            id: singleProbe

            Repeater {
                model: root.endingKinds

                AppRunRow.Ending {
                    required property var modelData

                    probe: true
                    Layout.preferredWidth: widest
                    ending: modelData.ending === "running" ? "" : modelData.ending
                    endingText: RunWords.ending(modelData.ending === "running" ? "" : modelData.ending)
                    tags: RunWords.tags(modelData, Run.state)
                }
            }
        }
        AppLabel {
            id: scopeThis

            role: "detail"
            font.weight: Theme.weightBold
            text: qsTr("This project")
        }
        AppLabel {
            id: scopeAll

            role: "detail"
            font.weight: Theme.weightBold
            text: qsTr("All projects")
        }
        AppLabel {
            id: projectWord

            role: "caps"
            text: qsTr("Project")
        }
        ColumnLayout {
            id: projectProbe

            Repeater {
                model: root.projectKinds

                AppLabel {
                    required property var modelData

                    text: modelData.project
                }
            }
        }
        ColumnLayout {
            id: experimentProbe

            Repeater {
                model: root.experimentKinds

                AppLabel {
                    required property var modelData

                    text: modelData.experiment
                    leftPadding: modelData.kind === "analysis" ? Theme.iconTiny + Theme.space1 : 0
                }
            }
        }
    }
    // Measures the columns of a row for the header (a row's own fixed widths).
    AppRunRow {
        id: probe
        visible: false
        width: list.width
        height: 0
        showProject: root.all
        projectWidth: root.projectWant
        projectMinWidth: root.projectMinWidth
        parametersOn: probe.parametersFit
        nameWidth: root.nameColumn
        sampleWidth: root.sampleColumn
        pointsWidth: root.pointsColumn
        durationWidth: root.durationColumn
        experimentMinWidth: root.experimentMinWidth
        parametersMinWidth: root.parametersMinWidth
        endingNeed: Math.max(endingProbe.implicitWidth, endingHead.wanted)
        endingSingle: singleProbe.implicitWidth
        experimentNeed: experimentProbe.implicitWidth
    }
    // The names of the columns are the ones of AppRunRow; the keys of Tab, Home and the like are the table's.
    // The keys of the screen (the footer tells them): A switches the scope when no field has the focus (a
    // field takes the letter as its own), Shift+A analyses, C compares; in an open run Ctrl+E exports, F2
    // asks for the details and Shift+A for the analysis; Alt+1 .. Alt+9 choose a plot from anywhere in the
    // view, the notes field too (which would type the digit).
    AppActions {
        id: keys
        objectName: "runsActions"
        inherit: root.windowActions
        readonly property bool onList: !root.opened && !root.comparing
        readonly property bool inView: root.opened && view.hasFocus
        actions: [
            { id: "scope", key: "A", label: qsTr("all projects"), enabled: keys.onList, run: () => { Runs.scope = root.all ? "project" : "all" } }, // lint-ok: keys and ids, not shown: A, all, project, scope
            { id: "analyse", key: "Shift+A", label: qsTr("analyse"), enabled: keys.onList, run: () => root.askAnalyse(root.chosenFolders(), Qt.Key_A) }, // lint-ok: keys and ids, not shown: Shift+A, analyse
            { id: "compare", key: "C", label: qsTr("compare"), enabled: keys.onList && Runs.selection.length > 1, shown: keys.onList, run: () => root.askCompare() }, // lint-ok: keys and ids, not shown: C, compare
            { id: "export", key: "Ctrl+E", label: qsTr("export"), enabled: keys.inView, shown: root.opened, run: () => view.openExport() }, // lint-ok: keys and ids, not shown: Ctrl+E, export
            { id: "edit-run", key: "F2", silent: true, enabled: keys.inView && !view.going, run: () => view.editRequested() }, // lint-ok: an action id and a key, not shown
            { id: "analyse-run", key: "Shift+A", silent: true, enabled: keys.inView && !view.going, run: () => view.analyseRequested() } // lint-ok: an action id and a key, not shown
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
    Keys.onPressed: event => { event.accepted = keys.handle(event) }

    Keys.onTabPressed: event => {
    const focused = Window.window ? Window.window.activeFocusItem : null
        const next = focused ? focused.nextItemInFocusChain(true) : null
        if (root.nextItem && next && !listPage.contains(listPage.mapFromItem(next, 0, 0)) && !view.contains(view.mapFromItem(next, 0, 0))) {
            root.nextItem.forceActiveFocus(Qt.TabFocusReason)
            event.accepted = true
        }
    }

    AppMenu {
        id: exportMenu
        objectName: "listExportMenu"
        items: [
            { id: "csv", text: qsTr("Export as CSV"), iconName: "external-link" },  // lint-ok: the id csv of a menu entry, not shown
            { id: "feather", text: qsTr("Export as Feather"), iconName: "external-link" }  // lint-ok: the id feather of a menu entry, not shown
        ]
        onTriggered: itemId => Runs.exportList(itemId)
    }
    AppMenu {
        id: rowMenu
        objectName: "runMenu"
        items: root.menuFor(root.menuIndex, Runs.selection, Runs.rows, Experiments.offers)
        onTriggered: itemId => root.runMenu(itemId)
    }
    AppConfirmDialog {
        id: trash

        property var folders: []
        property string label

        objectName: "trashRunDialog"
        title: folders.length > 1 ? qsTr("Move %n runs to the trash?", "", folders.length) : qsTr("Move %1 to the trash?").arg(label)
        message: folders.length > 1 ? qsTr("The folders of the runs go to the system trash. Nothing is deleted outright.")
            : qsTr("The run's folder goes to the system trash. Nothing is deleted outright.")
        confirmText: qsTr("Move to the trash")
        cancelText: qsTr("Cancel")
        danger: true
        onConfirmed: folders.length > 1 ? Runs.trashMany(folders) : Runs.trash(folders[0])
    }
    EditDetailsSheet {
        id: editSheet
    }
    MoveRunsSheet {
        id: moveSheet
    }
    AnalyseSheet {
        id: analyseSheet
        // the form of the analysis chosen; the sheet stays, with the reason, when it is refused.
        onChosen: item => {
            const back = analyseSheet.previousFocus
            const keyboard = analyseSheet.keyboard
            if (analyseForm.show(item.ref, analyseSheet.runIds, back, keyboard, {}))
                analyseSheet.close()
            else
                analyseSheet.error = analyseForm.error
        }
    }
    AnalyseForm {
        id: analyseForm
    }
    // The result of an analysis opens like a run does.
    Connections {
        target: Analyses
        function onFinished(folder, state, error) {
            if (folder === "")
                return
            root.compareIds = [] // a Compare left open would show under the result
            Runs.openLinked(folder) // saved in the project of the first run read, not always this one
            root.goTo("runs") // lint-ok: a section code, not shown
        }
    }
}
