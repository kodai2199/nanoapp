pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge
import NanoApp.Screens

// The instruments: the header with its state and main action, then the instruments of this PC and the channels
// of this project. It shows what `Instruments` says and passes what is typed or clicked back; it decides nothing.
// The regions are in `Instruments/`; the screen holds the focus, the keys, the hints and the last refusal.
FocusScope {
    id: root
    objectName: "instrumentsScreen"
    readonly property alias header: header
    readonly property alias columnFrame: columnFrame
    readonly property alias banners: banners
    readonly property alias instruments: instruments
    readonly property alias popups: popups
    readonly property alias preparingTimer: preparingTimer

    // Tab order across the frame: where Tab goes from the last stop, and where Shift+Tab goes from the first.
    property Item prevItem
    property Item nextItem
    readonly property alias grid: instruments.grid
    readonly property alias body: body
    readonly property bool overlayOpen: popups.overlayOpen
    readonly property bool leaving: popups.zeroing.opened
    // A run has the instruments (the core's `lent`): what it would refuse "in-run" is shown disabled, in one place.
    readonly property bool inRun: Instruments.lent
    // The last control of the cards that had the focus: when a run disables it the focus goes to the main item.
    property Item heldFocus
    readonly property Item focused: Window.window ? Window.window.activeFocusItem : null
    // Where the focus is: "overlay", "grid", "card" or "other"; the status line follows it.
    readonly property string section: overlayOpen ? "overlay"  // lint-ok: a code or a format, not shown
        : focused === grid ? "grid" : Tree.holds(grid, focused) ? "card" : "other"  // lint-ok: a code or a format, not shown
    readonly property Item firstItem: header.firstLink ?? header.afterLinks
    property Item lastItem
    readonly property var current: Instruments.instruments[grid.currentIndex]
    readonly property bool noDriver: Instruments.active && Instruments.drivers.length === 0
        && Instruments.instruments.length === 0
    // A message that is not a field's: the last refusal.
    readonly property string message: refusal.message
    readonly property var reasons: InstrumentsWords.waitingTexts(Instruments.waiting, Instruments.instruments)
    // What the focused item is, by the name of the control (or of the component around it).
    readonly property string focusKind: kindOf(focused)
    // A channel box's list is open: its keys are the only ones that act.
    readonly property bool cardChoosing: instruments.choosing(focused)
    readonly property var hintItems: {
        const find = { ids: ["finder"], label: qsTr("find") }
        const projects = { ids: ["back"], label: qsTr("overview") }
        const add = { ids: ["add-instrument"], label: qsTr("add instrument") }
        const tab = { keys: [KeyLabels.tab], label: qsTr("next field"), by: true }
        // In order of importance, movement last: a narrow window leaves out what is at the end.
        const pick = [{ keys: [KeyLabels.enter], label: qsTr("choose"), by: true }, { keys: [KeyLabels.esc], label: qsTr("close"), by: true },
                      { keys: KeyLabels.vertical, label: qsTr("move"), by: true }]
        if (section === "overlay") {
            if (popups.zeroing.opened)
                return popups.zeroing.stuck || popups.zeroing.waiting ? [{ keys: [KeyLabels.tab], label: qsTr("next"), by: true }, { keys: [KeyLabels.enter], label: qsTr("choose"), by: true }] : []
            if (popups.addSheet.opened) {
                if (popups.addSheet.choosing)
                    return pick
                const close = { keys: [KeyLabels.esc], label: qsTr("close"), by: true }
                const what = enterLabel(focusKind)
                if (focusKind === "addCancel")
                    return [tab, { keys: [KeyLabels.enter, KeyLabels.esc], label: qsTr("close"), by: true }]
                return what === "" ? [tab, close] : [tab, { keys: [KeyLabels.enter], label: what, by: true }, close]
            }
            return [{ keys: [KeyLabels.tab], label: qsTr("next"), by: true }, { keys: [KeyLabels.enter], label: qsTr("choose"), by: true },
                    { keys: [KeyLabels.esc], label: qsTr("cancel"), by: true }]
        }
        if (cardChoosing)
            return pick
        if (section === "grid") {
            const picked = current
            const list = [{ keys: [KeyLabels.enter], label: !picked ? qsTr("add") : picked.status === "ok" ? qsTr("menu") : qsTr("connect"), by: true },
                          add]
            if (picked)
                list.push({ keys: [KeyLabels.del], label: qsTr("remove"), by: true })
            return list.concat([find, projects, { keys: KeyLabels.arrows, label: qsTr("move"), by: true }])
        }
        if (section === "card") {
            const what = enterLabel(focusKind)
            return (what === "" ? [tab] : [tab, { keys: [KeyLabels.enter], label: what, by: true }]).concat([add, find, projects])
        }
        return Instruments.active ? [add, find, projects] : [find, projects]
    }
    // What the status line says: the finder, Esc and Ctrl+I are the window's keys, the rest the widgets' own.
    readonly property var hints: root.keys.hints
    // The window's keys, to name them in `keys`.
    property var windowActions
    readonly property AppActions keys: AppActions {
        objectName: "instrumentsActions"
        inherit: root.windowActions
        // Esc stops the walk of the focused channel; else it goes on (a field with unsaved text took it already).
        actions: []
        set: "now" // lint-ok: a name, not shown
        sets: ({ "now": root.hintItems }) // lint-ok: a name, not shown
    }
    // The bridge's clock (`Instruments.now()`): "Preparing the driver" counts from `since` on it. It ticks only while
    // some instrument is preparing and the screen is shown.
    readonly property bool preparing: Instruments.instruments.some(item => item.state === "preparing")
    property real now: Instruments.now()
    readonly property var notSafe: !Instruments.active || Instruments.closing || Instruments.stuck || Instruments.zeroing ? [] : Instruments.notSafe
    readonly property var notSafeBanner: InstrumentsWords.notSafeBanner(notSafe)
    property bool closeOverlays: false

    signal enterSidebar
    // A section is wanted: "overview" (the crumb of the project).
    signal goTo(string section)

    readonly property var kinds: ["wiredBox", "limitField", "zeroKept", // lint-ok: control names, not shown
        "foundRow", "searchAgain", "searchDetails", "driverChoice", "addressField", "instrumentName", "addCancel", "addConfirm"] // lint-ok: control names, not shown

    function kindOf(item) {
        for (let found = item; found; found = found.parent) {
            if (kinds.includes(found.objectName))
                return found.objectName
        }
        return ""
    }

    // What Enter does on the focused item, in a word; "" when the hint would say nothing true.
    function enterLabel(kind) {
        switch (kind) {
        case "driverChoice":
            return qsTr("open")
        case "wiredBox": case "limitField":
            return qsTr("apply")
        case "zeroKept":
            return qsTr("zero")
        case "foundRow":
            return qsTr("choose")
        case "searchAgain":
            return qsTr("search")
        case "searchDetails":
            return qsTr("open")
        case "addressField": case "instrumentName": case "addConfirm":
            return qsTr("add")
        }
        return ""
    }

    function openAdd() {
        if (Instruments.active && !root.overlayOpen && !root.inRun)
            popups.addSheet.open()
    }

    // "Search for instruments": the sheet opens and searches, and one that is open searches again.
    function searchInstruments() {
        if (popups.addSheet.opened)
            Instruments.search()
        else
            root.openAdd()
    }

    function focusMain(reason) {
        const how = reason ?? Qt.TabFocusReason
        if (grid.visible) {
            grid.forceActiveFocus(how)
            return true
        }
        if (instruments.emptyAdd.visible) {
            instruments.emptyAdd.forceActiveFocus(how)
            return true
        }
        if (Instruments.active && header.afterLinks) {
            header.afterLinks.forceActiveFocus(how)
            return true
        }
        return false
    }

    function focusInstrument(name) {
        const index = Instruments.instruments.findIndex(item => item.name === name)
        instruments.grid.currentIndex = index >= 0 ? index : 0
        grid.forceActiveFocus(Qt.TabFocusReason)
    }

    function activate(index) {
        const item = Instruments.instruments[index]
        if (root.inRun)
            return
        if (!item)
            root.openAdd()
        else if (item.status === "ok")
            popups.dialogs.openMenu(item, instruments.grid.cardAt(index), Qt.point(instruments.grid.cardAt(index).width / 2, instruments.grid.cardAt(index).height))
        else
            Instruments.connectInstrument(item.name)
    }

    function usable(item) {
        return item && item.visible && item.enabled
    }

    function findLast() {
        return instruments.lastStop() ?? (grid.visible ? grid : instruments.emptyLast.visible ? instruments.emptyLast : root.firstItem)
    }

    // The body shows the focused control: the page scrolls to it.
    function reveal(item) {
        if (!item || !Tree.holds(column, item))
            return
        const target = item === grid ? grid : item
        const top = target.mapToItem(column, 0, 0).y + column.y
        const bottom = top + target.height
        if (item === grid || top - Theme.space3 < body.contentY)
            body.contentY = Math.max(0, item === grid ? 0 : top - Theme.space3)
        else if (bottom + Theme.space3 > body.contentY + body.height)
            body.contentY = Math.min(Math.max(0, body.contentHeight - body.height), bottom + Theme.space3 - body.height)
    }

    onInRunChanged: Qt.callLater(root.settleLock)

    function settleLock() {
        const held = root.heldFocus
        // A control that disables gives the focus up to the item around the cards (or to none).
        if (root.inRun && held && !root.usable(held) && (!root.focused || Tree.holds(root.focused, instruments))) {
            root.heldFocus = null
            root.focusMain()
        }
    }

    onFocusedChanged: {
        if (Tree.holds(instruments, root.focused))
            root.heldFocus = root.focused
        else if (root.focused && !Tree.holds(root.focused, instruments))
            root.heldFocus = null
        root.lastItem = root.findLast()
        root.reveal(root.focused)
    }
    Component.onCompleted: {
        root.lastItem = root.findLast()
    }

    Keys.onEscapePressed: event => { event.accepted = root.keys.handle(event) }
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

    Timer {
        id: preparingTimer
        interval: 1000
        repeat: true
        running: root.preparing && root.visible
        triggeredOnStart: true
        onTriggered: root.now = Instruments.now()
    }

    Connections {
        target: Instruments
        function onActiveChanged() {
            if (!Instruments.active) {
                // The instruments are being reopened: what was open on the old one goes, and the focus comes back here.
                root.closeOverlays = true
                popups.closeAll()
            } else if (root.closeOverlays) {
                root.closeOverlays = false
                Qt.callLater(root.focusMain)
            }
        }
        function onRefusedProblem(action, problem) {
            // the switch is Settings' to tell while it is open; a failed save is the window's (Wiring)
            if (action === "setShowSimulated" && (Shell.section !== "instruments" || Navigator.sheets.indexOf("settings") >= 0 || problem.code === "os-error"))
                return
            if (action === "reload" && Navigator.sheets.indexOf("settings") >= 0)
                return
            if (action === "open" || action === "leave")
                return
            if (popups.refuse(action, problem))
                return
            refusal.show(action, problem)
        }
    }

    InstrumentsRefusal {
        id: refusal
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

        InstrumentsHeader {
            id: header
            prevItem: root.prevItem
            inRun: root.inRun
            reasons: root.reasons
            onOverviewRequested: root.goTo("overview") // lint-ok: code, not shown
            onExperimentsRequested: Shell.setSection("experiments") // lint-ok: a screen name, not shown
            onAddRequested: root.openAdd()
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space5
        }


        AppScroller {
            id: body
            contentHeight: column.height + column.y * 2
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: -column.x
            Layout.rightMargin: -column.x

            ColumnLayout {
                id: column
                x: instruments.grid.margin
                y: instruments.grid.margin
                width: body.width - instruments.grid.margin * 2
                spacing: Theme.space3

                InstrumentsBanners {
                id: banners
                    message: root.message
                    notSafe: root.notSafe
                    notSafeBanner: root.notSafeBanner
                    noDriver: root.noDriver
                    messageActionText: refusal.problem.code === "runs-waiting" ? qsTr("Open the queue") : ""
                    onMessageAction: Navigator.open("queue", {}) // lint-ok: a name, not shown
                    onMessageClosed: refusal.dismiss()
                    Layout.fillWidth: true
                }
                InstrumentsList {
                    id: instruments
                    inRun: root.inRun
                    now: root.now
                    noDriver: root.noDriver
                    onActivated: index => root.activate(index)
                    onRemoveAsked: index => popups.dialogs.askRemove(Instruments.instruments[index])
                    onMenuAsked: (index, where) => popups.dialogs.openMenu(Instruments.instruments[index], instruments.grid.cardAt(index), where)
                    onAddRequested: root.openAdd()
                    onFindRequested: root.searchInstruments()
                    onLeftEdge: root.enterSidebar()
                    onDownEdge: instruments.focusBelow()
                    Layout.fillWidth: true
                }
            }
        }
    }

    InstrumentsDialogs {
        id: popups
        anchors.fill: parent
        onInstrumentAdded: name => {
            refusal.dismiss()
            Qt.callLater(() => root.focusInstrument(name))
        }
        onInstrumentChanged: name => Qt.callLater(() => name !== "" ? root.focusInstrument(name) : root.focusMain())
    }
}
