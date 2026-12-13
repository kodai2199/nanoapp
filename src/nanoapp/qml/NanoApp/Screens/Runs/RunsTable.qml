pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge
import NanoApp.Screens

// The runs as a table: the columns (measured in `RunsColumns`) over the rows, virtualised. What a row asks for
// goes out as a signal; the screen decides.
Rectangle {
    id: root

    required property bool all
    required property int selectedCount
    required property Item nextItem
    readonly property alias table: table
    readonly property alias list: list
    readonly property alias columns: columns
    readonly property var current: Runs.rows[list.currentIndex]
    // The list's selection follows through changes of the list (by folder).
    property string currentFolder
    // Where the selection was: a list read again starts at the top, so this is what it goes back to.
    property int keptIndex: 0

    signal openRequested(int index)
    signal editRequested(var row)
    signal trashRequested(int index)
    signal menuRequested(int index, point where)
    signal enterSidebar

    function menuForCurrent() {
        const item = list.itemAtIndex(list.currentIndex)
        if (item)
            root.menuRequested(list.currentIndex, Qt.point(item.width / 2, item.height))
    }

    function itemAt(index) {
        return list.itemAtIndex(index)
    }

    function select(folder) {
        const index = Runs.rows.findIndex(row => row.folder === folder)
        if (index >= 0) {
            root.currentFolder = folder
            root.keptIndex = index
            list.currentIndex = index
        }
    }

    // The selection follows the run by folder; else its neighbour, never past the end.
    function reselect() {
        const index = Runs.rows.findIndex(row => row.folder === root.currentFolder)
        if (index >= 0)
            list.currentIndex = index
        else
            list.currentIndex = Math.max(0, Math.min(root.keptIndex, Runs.rows.length - 1))
        root.keptIndex = list.currentIndex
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

    RunsColumns {
        id: columns
        all: root.all
        listWidth: list.width
        // columns follow the width of the list, never the other way round
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Layout.leftMargin: Theme.space4
        Layout.rightMargin: columns.rightInset
        Layout.preferredHeight: Theme.controlHeight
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
                    if (row && root.selectedCount < 2 && row.outcome !== "running")
                        root.editRequested(row)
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
                    root.openRequested(here)
                    return
                case Qt.Key_Delete:
                    root.trashRequested(here)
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
                    when: columns.whenCompact ? Format.shortWhen(modelData.when, Language.language) : Format.when(modelData.when, Language.language)
                    whenLong: columns.whenCompact ? Format.longWhen(modelData.when, Language.language) : ""
                    whenCompact: columns.whenCompact
                    whenFullWidth: columns.whenFullWidth
                    whenShortWidth: columns.whenShortWidth
                    experimentOn: columns.experimentOn
                    experiment: modelData.experiment
                    analysis: modelData.kind === "analysis"
                    showProject: root.all
                    projectName: modelData.project
                    projectWidth: columns.projectWant
                    projectMinWidth: columns.projectMinWidth
                    projectKeep: columns.projectKeeps[modelData.project] ?? 0
                    nameKeep: columns.nameKeeps[modelData.name] ?? 0
                    parametersOn: columns.parametersFit
                    columnGap: columns.columnGap
                    runName: modelData.name
                    sample: modelData.sample
                    parameters: RunWords.parameterSummary(modelData.values, Experiments.offers, modelData.experiment)
                    // the file has no count until the run ends: the one going says what the run bar says
                    points: String(modelData.outcome === "running" && Run.view.busy ? (RunWords.progress(Run.view) >= 0 ? Run.view.done : Run.view.points) : modelData.points)
                    nameNeed: columns.nameNeed
                    nameMinWidth: columns.nameMinWidth
                    pointsOn: columns.pointsFit
                    sampleWidth: columns.sampleColumn
                    pointsWidth: columns.pointsColumn
                    durationWidth: columns.durationColumn
                    experimentMinWidth: columns.experimentFloor
                    outcomeNeed: columns.outcomeNeed
                    outcomeSingle: columns.outcomeSingle
                    experimentNeed: columns.experimentNeed
                    parametersMinWidth: columns.parametersMinWidth
                    duration: modelData.duration
                    outcome: modelData.outcome === "running" ? "" : modelData.outcome
                    outcomeText: RunWords.outcomeText(modelData.outcome === "running" ? "" : modelData.outcome)
                    tags: RunWords.tags(modelData, Run.view.state)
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
                    onActivated: root.openRequested(index)
                    onMenuRequested: where => {
                        list.currentIndex = index
                        table.forceActiveFocus(Qt.MouseFocusReason)
                        root.menuRequested(index, where)
                    }
                }
            }
        }
    }
}
