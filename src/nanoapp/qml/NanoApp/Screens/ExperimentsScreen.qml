pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The experiments of a project: one card for each experiment the plugins offer, with the one line that
// says whether it can start and the way out of what stops it; a plugin that cannot be read has its own
// card and cannot be opened. Shows what `Experiments` says and passes keys and clicks back; the words
// are in `ExperimentWords`. The page of an experiment is shown by the section in place of this list.
FocusScope {
    id: root
    objectName: "experimentsScreen"

    // Tab order across the frame: Tab goes on from the last stop, Shift+Tab from the first.
    property Item prevItem
    property Item nextItem
    readonly property alias grid: grid
    readonly property alias columnFrame: columnFrame
    readonly property alias findField: find
    readonly property alias orderSwitch: orderSwitch
    // What the tests read, found by property (see tests/harness/screen.py).
    readonly property alias header: header
    readonly property alias mainButton: mainButton
    readonly property alias messageBar: messageBar
    readonly property alias loadingLine: loadingLine
    readonly property alias emptyState: emptyState
    readonly property alias emptyOpenFolder: emptyFolder
    readonly property alias emptyRefresh: emptyRefreshButton
    readonly property alias nothingFoundState: nothingFoundState
    readonly property alias clearButton: clearButton
    readonly property alias pluginsLine: pluginsLine
    readonly property alias foldersText: foldersText
    readonly property alias folderLinks: folderLinks
    readonly property alias refreshButton: refreshButton
    // Every experiment offered, and those the filter keeps (the grid shows these).
    readonly property var offers: Experiments.offers
    readonly property var shown: Experiments.shown
    readonly property bool loading: Experiments.loading && root.offers.length === 0
    readonly property bool none: !Experiments.loading && root.offers.length === 0
    readonly property bool hasOffers: root.offers.length > 0
    readonly property bool filtering: Experiments.filter.trim() !== ""
    readonly property bool nothingFound: root.hasOffers && root.shown.length === 0
    readonly property bool showList: root.shown.length > 0
    readonly property var current: root.shown[grid.currentIndex]
    readonly property bool overlayOpen: false
    readonly property Item firstItem: header.firstLink ?? (root.showList ? mainButton : root.hasOffers ? find.field : root.none ? emptyRefreshButton : null)
    readonly property Item lastItem: root.hasOffers ? refreshButton : root.none ? emptyRefreshButton : null
    // The last stop before the folder links (and Refresh).
    readonly property Item listStop: root.showList ? grid : root.nothingFound ? clearButton : orderSwitch
    readonly property bool preparingAny: root.offers.some(offer => offer.preparing)
    // What the status line says; F3 and the sections are the window's keys, D is this screen's.
    readonly property var hints: root.keys.hints
    // The window's keys, to name them in `keys`.
    property var windowActions
    // The last refusal as `{problem, plugin}` (null: none; `plugin` only when a build failed); the message
    // says it in the language of the day.
    property var refusal: null
    readonly property string message: root.refusal === null ? "" : ExperimentWords.refusal(root.refusal.problem, root.refusal.plugin)
    // The clock, in seconds, that a preparing plugin's time is counted on (`since` is on it too).
    property real now: Date.now() / 1000
    // True once the user moved the selection: the first one is the last used experiment.
    property bool chosen: false
    property bool picking: false
    // The refs of the damaged plugins whose details are open.
    property var faultsOpen: ({})

    signal enterSidebar
    // A section is wanted: "instruments" (the way out of most blockers).
    signal goTo(string section)

    function lastIndex() {
        return root.shown.findIndex(offer => offer.ref === Experiments.lastUsed)
    }

    function pickLast() {
        if (root.chosen || root.shown.length === 0)
            return
        const index = root.lastIndex()
        root.picking = true
        grid.currentIndex = index >= 0 ? index : 0
        root.picking = false
    }

    function notPrepared(offer) {
        return !offer.preparing && offer.blockers.some(blocker => blocker.code === "preparing")
    }

    // Enter on an experiment: its page opens (even when something stops it: the page says what); a plugin
    // not prepared yet is prepared first; one that cannot be read cannot be opened.
    function enter(offer) {
        if (!offer)
            return
        root.refusal = null
        if (root.notPrepared(offer) || offer.again)
            Experiments.prepare(offer.ref)
        else if (!offer.preparing)
            Experiments.open(offer.ref) // a damaged plugin's is refused there, in words
    }

    // The lines "Copy" takes: of an SDK too old, while the card says it whole ("" none).
    function copyOf(offer) {
        return offer?.problem?.code === "sdk-old" && root.faultsOpen[offer.ref] === true ? offer.problem.facts.lines : "" // lint-ok: a code, not shown
    }

    // A card with a fault to show: a plugin being read has none yet.
    function faulty(offer) {
        return !!offer && Messages.has(offer.problem) && offer.problem.code !== "plugin-reading" // lint-ok: a code, not shown
    }

    // A way out on a card.
    function toggleFault(offer) {
        const open = Object.assign({}, root.faultsOpen)
        if (open[offer.ref])
            delete open[offer.ref]
        else
            open[offer.ref] = true
        root.faultsOpen = open
    }

    function act(offer, action) {
        root.refusal = null
        if (action === "details") {
            root.toggleFault(offer)
        } else if (action === "instruments" || action === "refresh") {  // Refresh is on the Instruments page
            root.goTo("instruments") // lint-ok: a code, not shown
        } else if (action === "open") {  // a form made before the plugin changed: opened anew
            Experiments.open(offer.ref)
        } else if (action === "run") {
            const name = offer.blocker.facts.experiment
            const going = root.offers.find(item => item.name === name)?.ref ?? (Run.runRef !== "" ? Run.runRef : offer.ref)
            Experiments.open(going)
        } else if (action === "prepare") {
            Experiments.prepare(offer.ref)
        } else if (action === "cancel") {
            Experiments.cancelPrepare(offer.ref)
        }
    }

    // The folder links join the Tab order between the cards (or what stands for them) and Refresh.
    function linkFolders() {
        const n = folderLinks.count
        const before = root.listStop
        for (let i = 0; i < n; i++) {
            const link = folderLinks.itemAt(i)
            link.KeyNavigation.backtab = i > 0 ? folderLinks.itemAt(i - 1) : before
            link.KeyNavigation.tab = i < n - 1 ? folderLinks.itemAt(i + 1) : refreshButton
        }
        const after = n > 0 ? folderLinks.itemAt(0) : refreshButton
        grid.KeyNavigation.tab = after
        clearButton.KeyNavigation.tab = after
        orderSwitch.KeyNavigation.tab = root.showList ? grid : root.nothingFound ? clearButton : after
        find.field.KeyNavigation.tab = orderSwitch
        find.field.KeyNavigation.backtab = root.showList ? mainButton : (header.lastLink ?? root.prevItem)
        refreshButton.KeyNavigation.backtab = n > 0 ? folderLinks.itemAt(n - 1) : before
    }

    function clearFilter() {
        find.text = ""
    }

    function focusFind() {
        if (find.visible)
            find.field.forceActiveFocus(Qt.ShortcutFocusReason)
    }

    // Esc: a filter on is cleared and the focus goes to the list; false when there is none (the project is left).
    function back() {
        if (Experiments.filter !== "" || find.text !== "") {
            root.clearFilter()
            root.focusMain()
            return true
        }
        return false
    }

    function focusMain(reason) {
        if (root.showList) {
            grid.forceActiveFocus(reason ?? Qt.TabFocusReason)
            return true
        }
        if (root.nothingFound) {
            find.field.forceActiveFocus(reason ?? Qt.TabFocusReason)
            return true
        }
        if (root.none) {
            emptyRefreshButton.forceActiveFocus(reason ?? Qt.TabFocusReason)
            return true
        }
        return false
    }

    // A list that arrives while nothing of this screen holds the focus: the screen takes it.
    function keepFocus() {
        const item = Window.window ? Window.window.activeFocusItem : null
        // A focus on something no longer shown (the empty state's button once cards arrive) is lost.
        for (let found = item; found && item.visible; found = found.parent) {
            if (found === root)
                return
        }
        if (root.visible)
            root.focusMain()
    }

    // D opens the details of a damaged plugin's card.
    readonly property AppActions keys: AppActions {
        objectName: "experimentsActions"
        inherit: root.windowActions
        actions: [
            { id: "copy", key: "C", label: qsTr("copy"), enabled: root.showList && grid.activeFocus && root.copyOf(root.current) !== "", shown: root.showList && root.copyOf(root.current) !== "", run: () => (grid.cardAt(grid.currentIndex) as AppExperimentCard).copyButton.clicked() }, // lint-ok: keys and ids, not shown: C, copy
            { id: "details", key: "D", label: qsTr("details"), enabled: root.showList && grid.activeFocus && root.faulty(root.current), shown: root.showList && root.faulty(root.current), run: () => root.toggleFault(root.current) } // lint-ok: keys and ids, not shown: D, details
        ]
        set: root.showList ? "list" : root.hasOffers ? "offers" : "none" // lint-ok: names, not shown
        sets: ({
            "list": [ // lint-ok: a name, not shown
                { keys: [KeyLabels.enter], label: qsTr("open"), by: "the cards" }, // lint-ok: keys and ids, not shown: the cards
                { ids: ["find-experiments"], label: qsTr("filter") },
                { ids: ["section-1", "section-2", "section-3"], label: qsTr("sections") }, // lint-ok: keys and ids, not shown: section-1, section-2, section-3
                "copy", // lint-ok: an action id, not shown
                "details", // lint-ok: an action id, not shown
                { keys: KeyLabels.vertical, label: qsTr("move"), by: "the cards" } // lint-ok: keys and ids, not shown: the cards
            ],
            "offers": [{ ids: ["find-experiments"], label: qsTr("filter") }, { ids: ["section-1", "section-2", "section-3"], label: qsTr("sections") }], // lint-ok: keys and ids, not shown: offers, section-1, section-2, section-3
            "none": [{ ids: ["section-1", "section-2", "section-3"], label: qsTr("sections") }] // lint-ok: keys and ids, not shown: none, section-1, section-2, section-3
        })
    }
    Keys.onPressed: event => { event.accepted = root.keys.handle(event) }

    onShowListChanged: {
        Qt.callLater(root.keepFocus)
        Qt.callLater(root.linkFolders)
    }
    onNothingFoundChanged: Qt.callLater(root.linkFolders)
    onNoneChanged: Qt.callLater(root.keepFocus)
    onShownChanged: Qt.callLater(root.pickLast)
    Component.onCompleted: {
        root.pickLast()
        Qt.callLater(root.linkFolders)
    }

    Connections {
        target: Experiments
        function onFilterChanged() { if (find.text !== Experiments.filter) find.text = Experiments.filter }
        function onLastUsedChanged() { Qt.callLater(root.pickLast) }
        function onRefusedProblem(action, problem) {
            root.refusal = { problem: problem }
        }
        function onPrepareFailed(plugin, problem) {
            root.refusal = { problem: problem, plugin: plugin }
        }
    }

    Timer {
        interval: 1000
        repeat: true
        running: root.preparingAny && root.visible
        triggeredOnStart: true
        onTriggered: root.now = Date.now() / 1000
    }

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

        AppContentHeader {
            id: header
            objectName: "experimentsHeader"
            prevItem: root.prevItem
            nextItem: root.showList ? mainButton : root.hasOffers ? find.field : root.none ? emptyRefreshButton : null
            initials: Users.users.find(user => user.folder === Shell.user)?.initials ?? ""
            crumbs: [Shell.userName, Messages.projectCrumb(Shell.project)]
            linkedCrumbs: [0, 1]
            onCrumbPicked: index => index === 0 ? Instruments.leave() : root.goTo("overview") // lint-ok: code, not shown
            title: qsTr("Experiments")
            wrapTexts: true  // the causes of unusable plugins are all read, on a second line when they do not fit
            subtitle: root.loading ? qsTr("Reading experiments…") : root.none ? "" : root.filtering ? qsTr("%1 of %n experiment(s)", "", root.offers.length).arg(root.shown.length)
                : ExperimentWords.count(root.offers)
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space5

            AppButton {
                id: mainButton
                objectName: "mainButton"
                visible: root.showList
                text: !root.current ? qsTr("Open")
                    : root.notPrepared(root.current) ? qsTr("Prepare %1").arg(root.current.name)
                    : root.current.preparing ? qsTr("Preparing %1…").arg(root.current.name) : qsTr("Open %1").arg(root.current.name)
                enabled: root.current !== undefined && !Messages.has(root.current.problem) && !root.current.preparing
                variant: "accent"
                large: true
                keys: [KeyLabels.enter]
                KeyNavigation.backtab: header.lastLink ?? root.prevItem
                KeyNavigation.tab: find.field
                onClicked: root.enter(root.current)
            }
        }

        RowLayout {
            visible: root.hasOffers
            spacing: Theme.space3
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space4

            AppSearchField {
                id: find
                field.objectName: "experimentsFindInput"
                field.maximumLength: 80
                placeholderText: qsTr("Filter experiments")
                clearLabel: qsTr("Clear the filter")
                keys: [KeyLabels.f3]
                Layout.fillWidth: false
                Layout.preferredWidth: Theme.findFieldWidth
                onTextChanged: if (Experiments.filter !== text) Experiments.filter = text
                onAccepted: {
                    if (root.showList) {
                        grid.currentIndex = 0
                        root.focusMain()
                    }
                }
                Keys.onDownPressed: if (root.showList) grid.forceActiveFocus(Qt.TabFocusReason)
            }
            Item {
                Layout.fillWidth: true
            }
            AppLabel {
                text: qsTr("Order by")
                role: "muted"
            }
            AppSegmented {
                id: orderSwitch
                objectName: "experimentsOrder"
                label: qsTr("Order by")
                model: [
                    { value: "last-used", text: qsTr("Last used") }, // lint-ok: a code, not shown: last-used
                    { value: "name", text: qsTr("Name") } // lint-ok: a code, not shown: name
                ]
                currentValue: Experiments.order
                KeyNavigation.backtab: find.field
                onActivated: value => Experiments.setOrder(value)
            }
        }

        AppMessage {
            id: messageBar
            visible: root.message !== ""
            tone: "error"
            text: root.message
            closeLabel: qsTr("Close")
            onClosed: root.refusal = null
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space3
        }

        AppStateDot {
            id: loadingLine
            visible: root.loading
            quiet: true
            status: "busy"
            text: qsTr("Reading experiments…")
            Layout.fillWidth: true
        }

        AppEmptyState {
            id: emptyState
            visible: root.none
            iconName: "flask-conical"
            title: qsTr("No experiments installed yet")
            text: ExperimentWords.emptyText(Experiments.pluginFolders)
            Layout.fillWidth: true
            Layout.fillHeight: true

            AppButton {
                id: emptyNewPlugin
                objectName: "emptyNewPlugin"
                text: qsTr("New plugin…")
                KeyNavigation.backtab: root.prevItem
                KeyNavigation.tab: emptyFolder.visible ? emptyFolder : emptyRefreshButton
                onClicked: Navigator.open("settings", { newPlugin: true }) // lint-ok: a name or a code, not shown
            }
            AppButton {
                id: emptyFolder
                objectName: "emptyOpenFolder"
                visible: Experiments.pluginFolders.length > 0
                text: qsTr("Open folder")
                KeyNavigation.backtab: emptyNewPlugin
                KeyNavigation.tab: emptyRefreshButton
                onClicked: Experiments.showPluginFolder(Experiments.pluginFolders[0])
            }
            AppButton {
                id: emptyRefreshButton
                objectName: "emptyRefresh"
                text: qsTr("Refresh")
                variant: "accent"
                keys: [KeyLabels.enter]
                KeyNavigation.backtab: emptyFolder.visible ? emptyFolder : emptyNewPlugin
                KeyNavigation.tab: root.nextItem
                onClicked: Experiments.reload()
            }
        }

        AppEmptyState {
            id: nothingFoundState
            visible: root.nothingFound
            iconName: "search"
            title: qsTr("No experiment matches")
            text: qsTr("No experiment matches “%1”.").arg(find.text.trim())
            Layout.fillWidth: true
            Layout.fillHeight: true

            AppButton {
                id: clearButton
                objectName: "experimentsClearFilter"
                text: qsTr("Clear the filter")
                onClicked: {
                    root.clearFilter()
                    root.focusMain()
                }
            }
        }

        AppCardGrid {
            id: grid
            objectName: "experimentGrid"
            clickOpens: true
            visible: root.showList
            label: qsTr("Experiments")
            model: root.shown
            keyRole: "ref" // lint-ok: a field of the offer, not shown
            minCardWidth: Theme.cardMinWidth
            // As tall as its cards while they fit, scrolling when they do not.
            readonly property real wanted: (grid.contentItem as Flickable).contentHeight
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredHeight: grid.wanted
            Layout.maximumHeight: grid.wanted
            Layout.leftMargin: -margin
            Layout.rightMargin: -margin
            Layout.topMargin: -margin
            KeyNavigation.backtab: orderSwitch
            KeyNavigation.tab: refreshButton
            onCurrentIndexChanged: if (grid.activeFocus && !root.picking) root.chosen = true
            onActivated: index => root.enter(root.shown[index])
            onLeftEdge: root.enterSidebar()

            delegate: AppExperimentCard {
                id: card

                required property var modelData
                readonly property var line: ExperimentWords.status(card.modelData, root.now, ExperimentWords.finished(Run.view.busy, Run.view.outcome), Experiments.prepareProgress[card.modelData.plugin])
                readonly property bool damaged: Messages.has(card.modelData.problem)

                name: card.modelData.name
                details: card.modelData.version !== "" ? qsTr("%1 %2").arg(SettingsWords.labelOf(card.modelData.plugin)).arg(card.modelData.version) : SettingsWords.labelOf(card.modelData.plugin)
                rolesText: card.reading ? Messages.said(card.modelData.problem) : ExperimentWords.needs(card.modelData.roles)
                // still being read is no fault: the card says it whole, with nothing to press
                readonly property bool reading: card.modelData.problem?.code === "plugin-reading" // lint-ok: a code, not shown
                problem: card.damaged && !card.reading ? Messages.saidShort(card.modelData.problem) : "" // why, in a few words: the tag says it cannot be opened
                fault: Messages.said(card.modelData.problem)
                faultShown: card.damaged && root.faultsOpen[card.modelData.ref] === true
                file: card.modelData.file
                copyValue: root.copyOf(card.modelData)
                tag: card.damaged && !card.reading ? qsTr("Cannot be opened")
                    : !card.reading && card.modelData.ref === Experiments.lastUsed ? ExperimentWords.lastRun() : ""
                tagTone: Messages.has(card.modelData.problem) ? "danger" : "accent"
                status: card.line.tone
                statusText: card.line.text
                actionText: card.reading ? "" : card.damaged ? (card.faultShown ? qsTr("Hide details") : qsTr("Details"))
                    : card.line.action !== "" ? ExperimentWords.actionText(card.line.action) : ""
                actionKeys: card.damaged ? ["D"] : card.line.action === "instruments" || card.line.action === "refresh" ? ["1"]
                    : card.line.action === "prepare" && card.selected ? [KeyLabels.enter] : []
                againText: card.modelData.again ? qsTr("Prepare again") : ""
                onAgainClicked: root.act(card.modelData, "prepare") // lint-ok: an action code, not shown
                onClicked: root.chosen = true
                onActionClicked: root.act(card.modelData, card.damaged ? "details" : card.line.action) // lint-ok: an action code, not shown
                onActivated: root.chosen = true
            }
        }

        RowLayout {
            id: pluginsLine
            visible: root.hasOffers
            spacing: Theme.space3
            Layout.fillWidth: true
            Layout.topMargin: Theme.space3

            // The folders plugins are looked for in, each a link that shows it in the file manager; none known:
            // no line (the button stays).
            Flow {
                id: folderLine
                visible: Experiments.pluginFolders.length > 0
                spacing: Theme.space2
                Layout.fillWidth: true
                Layout.preferredWidth: 0

                AppLabel {
                    id: foldersText
                    text: ExperimentWords.lookedFor(Experiments.pluginFolders)
                    role: "muted"
                    height: Theme.controlHeightSmall
                    verticalAlignment: Text.AlignVCenter
                }
                Repeater {
                    id: folderLinks
                    model: Experiments.pluginFolders
                    onItemAdded: Qt.callLater(root.linkFolders)
                    onItemRemoved: Qt.callLater(root.linkFolders)

                    AppButton {
                        required property string modelData
                        objectName: "pluginFolderLink"
                        text: modelData
                        variant: "quiet"
                        small: true
                        width: Math.min(implicitWidth, folderLine.width)
                        onClicked: Experiments.showPluginFolder(modelData)
                    }
                }
            }
            Item {
                visible: Experiments.pluginFolders.length === 0
                Layout.fillWidth: true
            }
            AppButton {
                id: refreshButton
                objectName: "refreshButton"
                text: qsTr("Refresh")
                variant: "quiet"
                small: true
                KeyNavigation.backtab: root.listStop
                KeyNavigation.tab: root.nextItem
                onClicked: Experiments.reload()
            }
        }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
        }
    }
}
