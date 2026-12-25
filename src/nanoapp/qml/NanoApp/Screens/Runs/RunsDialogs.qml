pragma ComponentBehavior: Bound
import QtQuick
import NanoApp.Controls
import NanoApp.Bridge
import NanoApp.Screens

// What can be done to runs from the list: the menus, the questions (trash, details, move, analyse) and the
// sheets that ask them. The screen says which runs; this says whether and asks. A refusal goes out as
// `notice`; what only the screen can do (compare, export, open a result) goes out as a signal.
Item {
    id: root

    readonly property alias rowMenu: rowMenu
    readonly property alias exportMenu: exportMenu
    readonly property alias trash: trash
    readonly property alias editSheet: editSheet
    readonly property alias moveSheet: moveSheet
    readonly property alias analyseSheet: analyseSheet
    readonly property alias analyseForm: analyseForm
    readonly property bool overlayOpen: rowMenu.opened || exportMenu.opened || trash.opened || editSheet.opened || moveSheet.opened || analyseSheet.opened || analyseForm.opened
    property int menuIndex: -1
    readonly property string goingReason: qsTr("A run is going")

    signal notice(string text)
    // The form of an analysis was refused: what it said (`AnalyseForm.said`), as data, for the screen to word.
    signal analysisRefused(var said)
    signal compareRequested
    signal exportChosen(string kind, string folder)
    signal analysisOpened(string folder)

    function rowLabel(row) {
        return row.name !== "" ? row.name : row.experiment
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
        root.notice(root.goingReason)
        return true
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

    // The sheet of a run's details: from a list row (`row`, its run is not opened) or from the opened run's page
    // (`notes`: its box, which may say more than what is saved yet).
    function askEdit(row, notes) {
        if (row)
            editSheet.editRow(row)
        else
            editSheet.edit(Runs.opened.folder, Runs.opened.name ?? "", Runs.opened.sample ?? "", notes, Runs.opened.notes ?? "")
    }

    // Whether any of the rows named is still being measured.
    function going(folders) {
        return Runs.rows.some(row => folders.includes(row.folder) && row.outcome === "running")
    }

    // The entries of the menu of the row at `index`: what acts on one run (Open, Use these parameters, Edit details, the exports, Show) is off
    // with several chosen; Move and the trash take the selection; an entry that cannot is off with the reason.
    function menuFor(index, selection, rows, offers) {
        const row = rows[index]
        const chosen = !row ? [] : selection.includes(row.folder) ? selection : [row.folder]
        const several = chosen.length > 1
        const busy = rows.some(one => chosen.includes(one.folder) && one.outcome === "running")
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

    function openMenu(index, item, where) {
        const row = Runs.rows[index]
        if (!row || !item)
            return
        if (!Runs.selection.includes(row.folder))
            Runs.select(row.folder)
        root.menuIndex = index
        rowMenu.openAt(item, where)
    }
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
            root.compareRequested()
        } else if (id === "move") {
            root.askMove(root.targetsOf(root.menuIndex))
        } else if (id === "show") {
            Runs.show(row.folder)
        } else if (id === "trash") {
            root.askTrash(root.targetsOf(root.menuIndex))
        } else {
            root.exportChosen(id, row.folder)
        }
    }

    // Use these parameters on an analysis result: the Analyse form of its analysis, on the runs it read.
    Connections {
        target: Runs
        function onAnalysisWanted(ref, folders, record) {
            if (!analyseForm.show(ref, folders, null, false, record))
                root.analysisRefused(analyseForm.said)
        }
    }

    // The trash question for the one run open on its page.
    function trashOne(folder, label) {
        trash.folders = [folder]
        trash.label = label
        trash.open()
    }

    AppMenu {
        id: exportMenu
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
            const back = analyseSheet.focusReturn.previous
            const keyboard = analyseSheet.keyboard
            if (analyseForm.show(item.ref, analyseSheet.runIds, back, keyboard, null))
                analyseSheet.close()
            else
                analyseSheet.said = analyseForm.said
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
            root.analysisOpened(folder)
        }
    }
}
