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
    readonly property bool loading: Runs.loading && Runs.rows.length === 0
    readonly property bool noRuns: !Runs.loading && Runs.total === 0
    readonly property bool nothingFound: !Runs.loading && Runs.total > 0 && Runs.rows.length === 0
    readonly property bool showList: Runs.rows.length > 0
    readonly property alias table: table
    readonly property alias list: list
    readonly property alias findField: find
    readonly property alias view: view
    readonly property alias rowMenu: rowMenu
    readonly property var current: Runs.rows[list.currentIndex]
    // Columns of the list: a row's own width, or the header word when that is wider (never elided).
    readonly property int nameColumn: Math.max(probe.nameBase, nameHead.wanted)
    readonly property int sampleColumn: Math.max(probe.sampleBase, sampleHead.wanted)
    readonly property int pointsColumn: Math.max(probe.pointsBase, pointsHead.wanted)
    readonly property int durationColumn: Math.max(probe.durationBase, durationHead.wanted)
    readonly property int experimentMinWidth: Math.ceil(experimentHead.wanted)
    // The columns that depend on the room: those of the probe row below, which has the width of the list
    // and the widest ending and experiment of the rows, so the header and every row agree.
    readonly property real endingColumn: probe.endingColumn
    readonly property real experimentColumn: probe.experimentColumn
    // One row for each kind of ending and each experiment: what the two probes below measure.
    readonly property var endingKinds: distinct(Runs.rows, row => row.ending + "|" + row.tags.join(","))
    readonly property var experimentKinds: distinct(Runs.rows, row => row.experiment)
    readonly property int parametersMinWidth: Math.ceil(parametersHead.wanted)
    readonly property bool overlayOpen: rowMenu.opened || exportMenu.opened || trash.opened || view.overlayOpen
    readonly property Item firstItem: root.opened ? view.firstItem : header.firstLink ?? (exportButton.enabled ? exportButton : find)
    readonly property Item lastItem: root.opened ? view.lastItem : root.showList ? table : root.nothingFound ? clearButton : root.noRuns ? experimentsButton : find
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
    readonly property var hints: {
        if (root.opened)
            return [{ keys: [KeyLabels.esc], label: qsTr("back") },
                    { keys: [KeyLabels.ctrlE], label: qsTr("export") },
                    { keys: ["1", "2", "3"], label: qsTr("sections") }]
        if (root.showList)
            return [{ keys: [KeyLabels.enter], label: qsTr("open") },
                    { keys: [KeyLabels.slash], label: qsTr("filter") },
                    { keys: [KeyLabels.del], label: qsTr("move to trash") },
                    { keys: ["1", "2", "3"], label: qsTr("sections") }]
        return [{ keys: [KeyLabels.slash], label: qsTr("filter") },
                { keys: ["1", "2", "3"], label: qsTr("sections") }]
    }
    // Where the focus is (a hint for the tests): "view" when a run is opened, else "list".
    signal enterSidebar
    signal goTo(string section)

    readonly property string subtitle: {
        if (Runs.total === 0)
            return Runs.loading ? qsTr("Reading the runs…") : qsTr("No runs yet")
        if (Runs.filter.trim() !== "")
            return qsTr("%1 of %n run(s)", "", Runs.total).arg(Runs.rows.length)
        return root.lastStamp !== "" ? qsTr("%n run(s) · last %1", "", Runs.total).arg(RunWords.longWhen(root.lastStamp))
            : RunWords.runsText(Runs.total)
    }

    function rowLabel(row) {
        return row.name !== "" ? row.name : row.experiment
    }

    function open(index) {
        const row = Runs.rows[index]
        if (row)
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

    function askTrash(index) {
        const row = Runs.rows[index]
        if (!row)
            return
        trash.folder = row.folder
        trash.label = root.rowLabel(row)
        trash.open()
    }

    function openMenu(index, where) {
        const row = Runs.rows[index]
        const item = list.itemAtIndex(index)
        if (!row || !item)
            return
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
            Runs.useValues(row.folder)
        } else if (id === "show") {
            Runs.show(row.folder)
        } else if (id === "trash") {
            root.askTrash(root.menuIndex)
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
        if (root.opened) {
            view.commit()
            Runs.close()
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
    // A list that arrives (or empties) while nothing of this screen holds the focus: the screen takes it.
    function keepFocus() {
        const item = Window.window ? Window.window.activeFocusItem : null
        let inside = false
        for (let found = item; found && item !== root; found = found.parent) {
            if (found === listPage)
                inside = true
        }
        if (root.visible && !root.opened && !inside)
            root.focusMain()
    }
    onShowListChanged: Qt.callLater(root.keepFocus)
    onNoRunsChanged: Qt.callLater(root.keepFocus)
    onNothingFoundChanged: Qt.callLater(root.keepFocus)
    onVisibleChanged: if (!visible) root.pendingExport = ""
    Connections {
        target: Runs
        function onRowsChanged() { root.reselect() }
        function onFilterChanged() { if (find.text !== Runs.filter) find.text = Runs.filter }
        function onRefused(action, code, detail) {
            root.pendingExport = ""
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
            visible: !root.opened
            spacing: 0
            Layout.fillWidth: true
            Layout.fillHeight: true

            AppContentHeader {
                id: header
                objectName: "runsHeader"
                prevItem: root.prevItem
                nextItem: exportButton.enabled ? exportButton : find
                initials: Users.users.find(user => user.folder === Shell.user)?.initials ?? ""
                crumbs: [Shell.userName, Shell.project.split("/").join(" / ")]
                linkedCrumbs: [0, 1]
                onCrumbPicked: index => index === 0 ? Bench.leave() : root.goTo("bench") // lint-ok: code, not shown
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
                    id: mainButton
                    objectName: "mainButton"
                    text: qsTr("Open")
                    variant: "accent"
                    large: true
                    enabled: root.current !== undefined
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
                    keys: [KeyLabels.slash]
                    Layout.fillWidth: false
                    Layout.preferredWidth: Theme.findFieldWidth
                    onTextChanged: if (Runs.filter !== text) Runs.filter = text
                    onAccepted: root.focusMain()
                    Keys.onDownPressed: if (root.showList) table.forceActiveFocus(Qt.TabFocusReason)
                }
                Item {
                    Layout.fillWidth: true
                }
                AppLabel {
                    visible: root.showList
                    text: qsTr("Del moves the focused run to the trash")
                    color: Theme.textMuted
                    elide: Text.ElideLeft
                    Layout.maximumWidth: listPage.width - Theme.findFieldWidth - Theme.space4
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
                            text: qsTr("Parameters")
                            Layout.fillWidth: true
                            Layout.preferredWidth: 0
                            Layout.minimumWidth: root.parametersMinWidth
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
                                root.askTrash(here)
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
                            list.currentIndex = Math.max(0, Math.min(count - 1, to))
                            root.currentFolder = root.current?.folder ?? ""
                            root.keptIndex = list.currentIndex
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
                                when: RunWords.when(modelData.when)
                                experiment: modelData.experiment
                                runName: modelData.name
                                sample: modelData.sample
                                parameters: RunWords.parameterSummary(modelData.values, Experiments.offers, modelData.experiment)
                                points: String(modelData.points)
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
                                tags: RunWords.tags(modelData)
                                focusPolicy: Qt.NoFocus
                                selected: list.currentIndex === index
                                focusShown: table.visualFocus && list.currentIndex === index
                                hasMenu: true
                                menuLabel: qsTr("Run menu")
                                onClicked: {
                                    list.currentIndex = index
                                    root.currentFolder = modelData.folder
                                    root.keptIndex = index
                                    table.forceActiveFocus(Qt.MouseFocusReason)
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
        RunView {
            id: view
            visible: root.opened
            prevItem: root.prevItem
            nextItem: root.nextItem
            Layout.fillWidth: true
            Layout.fillHeight: true
            onBack: root.back()
            onEnterSidebar: root.enterSidebar()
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
                    tags: RunWords.tags(modelData)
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
                    tags: RunWords.tags(modelData)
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
        items: [
            { id: "open", text: qsTr("Open"), keys: [KeyLabels.enter], iconName: "folder-open" },  // lint-ok: the id open of a menu entry, not shown
            { id: "use", text: qsTr("Use these values"), iconName: "flask-conical" },  // lint-ok: the id use of a menu entry, not shown
            { separator: true },
            { id: "csv", text: qsTr("Export as CSV"), iconName: "external-link" },  // lint-ok: the id csv of a menu entry, not shown
            { id: "feather", text: qsTr("Export as Feather"), iconName: "external-link" },  // lint-ok: the id feather of a menu entry, not shown
            { id: "png", text: qsTr("Export as PNG"), iconName: "external-link" },  // lint-ok: the id png of a menu entry, not shown
            { id: "show", text: qsTr("Show in the file manager"), iconName: "folder" }, // lint-ok: the id of a menu entry, not shown
            { separator: true },
            { id: "trash", text: qsTr("Move to the trash"), keys: [KeyLabels.del], danger: true, iconName: "trash-2" },  // lint-ok: the id trash of a menu entry, not shown
            { note: true, text: qsTr("Goes to the system trash. Nothing is deleted.") }
        ]
        onTriggered: itemId => root.runMenu(itemId)
    }
    AppConfirmDialog {
        id: trash

        property string folder
        property string label

        objectName: "trashRunDialog"
        title: qsTr("Move %1 to the trash?").arg(label)
        message: qsTr("The run's folder goes to the system trash. Nothing is deleted outright.")
        confirmText: qsTr("Move to the trash")
        cancelText: qsTr("Cancel")
        danger: true
        onConfirmed: Runs.trash(folder)
    }
}
