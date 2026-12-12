pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge
import NanoApp.Screens

// The bench: the header with its state and main action, then the instruments of this PC and the channels
// of this project. It shows what `Bench` says and passes what is typed or clicked back; it decides nothing.
// The regions are in `Bench/`; the screen holds the focus, the keys, the hints and the last refusal.
FocusScope {
    id: root
    objectName: "benchScreen"
    readonly property alias header: header
    readonly property alias checklist: checklist
    readonly property alias banners: banners
    readonly property alias instruments: instruments
    readonly property alias roles: roles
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
    readonly property bool inRun: Bench.lent
    // The last control of the cards that had the focus: when a run disables it the focus goes to the main item.
    property Item heldFocus
    readonly property Item focused: Window.window ? Window.window.activeFocusItem : null
    // Where the focus is: "overlay", "grid", "card" or "other"; the status line follows it.
    readonly property string section: overlayOpen ? "overlay"  // lint-ok: a code or a format, not shown
        : holds(grid, focused) ? "grid" : holds(roles.cards, focused) ? "card" : "other"  // lint-ok: a code or a format, not shown
    readonly property Item firstItem: header.firstLink ?? header.afterLinks
    property Item lastItem
    readonly property int instrumentCount: Bench.instruments.length
    readonly property var current: Bench.instruments[grid.currentIndex]
    readonly property bool noDriver: Bench.active && Bench.drivers.length === 0
        && Bench.instruments.length === 0
    // A message that is not a field's: the last refusal.
    readonly property string message: refusal.message
    // The bound roles that work without limits.
    readonly property var unlimited: Bench.roles.filter(entry => entry.channel !== "" && entry.accepted)
    readonly property var reasons: BenchWords.waitingTexts(Bench.waiting, Bench.instruments, Bench.roles, Bench.lists)
    // What the focused item is, by the name of the control (or of the component around it).
    readonly property string focusKind: kindOf(focused)
    // A channel box's list is open: its keys are the only ones that act.
    readonly property bool cardChoosing: roles.choosing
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
        return Bench.active ? [add, find, projects] : [find, projects]
    }
    // What the status line says: the finder, Esc and Ctrl+I are the window's keys, the rest the widgets' own.
    readonly property var hints: keys.hints
    // The window's keys, to name them in `keys`.
    property var windowActions
    AppActions {
        id: keys
        objectName: "benchActions"
        inherit: root.windowActions
        // Esc stops the walk of the focused channel; else it goes on (a field with unsaved text took it already).
        actions: [{ id: "stop-walk", key: "Esc", silent: true, enabled: root.cardOf(root.focused)?.entry.walking === true, run: () => root.cardOf(root.focused).stopWalk() }] // lint-ok: an action id and a key, not shown
        set: "now" // lint-ok: a name, not shown
        sets: ({ "now": root.hintItems }) // lint-ok: a name, not shown
    }
    // The bridge's clock (`Bench.now()`): "Preparing the driver" counts from `since` on it. It ticks only while
    // some instrument is preparing and the screen is shown.
    readonly property bool preparing: Bench.instruments.some(item => item.state === "preparing")
    property real now: Bench.now()
    readonly property var notSafe: !Bench.active || Bench.closing || Bench.stuck || Bench.zeroing ? [] : Bench.notSafe
    readonly property var notSafeBanner: BenchWords.notSafeBanner(notSafe, Bench.roles)
    // The channels the bench set away from zero.
    readonly property var away: BenchWords.awayTexts(Bench.roles)
    property bool closeOverlays: false

    signal enterSidebar
    // A section is wanted: "overview" (the crumb of the project).
    signal goTo(string section)

    function holds(ancestor, item) {
        for (let found = item; found; found = found.parent) {
            if (found === ancestor)
                return true
        }
        return false
    }

    readonly property var kinds: ["channelChoiceBox", "limitField", "setField", "warnButton", "setButton", // lint-ok: control names, not shown
        "foundRow", "searchAgain", "driverChoice", "addressField", "instrumentName", "addCancel", "addConfirm"] // lint-ok: control names, not shown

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
        case "channelChoiceBox": case "driverChoice":
            return qsTr("open")
        case "limitField": case "setField":
            return qsTr("apply")
        case "setButton":
            return cardOf(focused)?.entry.walking ? qsTr("stop") : qsTr("set")
        case "foundRow":
            return qsTr("choose")
        case "searchAgain":
            return qsTr("search")
        case "addressField": case "instrumentName": case "addConfirm":
            return qsTr("add")
        }
        return ""
    }

    function cardOf(item) {
        for (let found = item; found; found = found.parent) {
            if (found.objectName === "channelCard")
                return found
        }
        return null
    }

    function openAdd() {
        if (Bench.active && !root.overlayOpen && !root.inRun)
            popups.addSheet.open()
    }

    // "Search for instruments": the sheet opens and searches, and one that is open searches again.
    function searchInstruments() {
        if (popups.addSheet.opened)
            Bench.search()
        else
            root.openAdd()
    }

    function focusMain(reason) {
        const how = reason ?? Qt.TabFocusReason
        if (grid.visible) {
            grid.forceActiveFocus(how)
            return true
        }
        if (header.mainButton.visible) {
            header.mainButton.forceActiveFocus(how)
            return true
        }
        return false
    }

    function focusInstrument(name) {
        const index = Bench.instruments.findIndex(item => item.name === name)
        instruments.grid.currentIndex = index >= 0 ? index : 0
        grid.forceActiveFocus(Qt.TabFocusReason)
    }

    // The checklist's step: the focus goes where it is done.
    function goToStep(step) {
        if (step === "instruments")
            root.focusMain()
        else if (step === "roles")
            root.chooseChannels()
        else if (!roles.limitsOf(Bench.todo.code === "set-limits" ? Bench.todo.name : (Bench.roles[0]?.name ?? "")))
            root.focusMain()
    }

    function chooseChannels() {
        if (!roles.chooseChannels())
            root.focusMain()
    }

    function activate(index) {
        const item = Bench.instruments[index]
        if (root.inRun)
            return
        if (!item)
            root.openAdd()
        else if (item.status === "ok")
            popups.dialogs.openMenu(item, instruments.grid.cardAt(index), Qt.point(instruments.grid.cardAt(index).width / 2, instruments.grid.cardAt(index).height))
        else
            Bench.connectInstrument(item.name)
    }

    function mainAction() {
        const code = Bench.todo.code
        if (code === "experiments")
            Shell.setSection("experiments") // lint-ok: a code, not shown
        else if (code === "add-instrument")
            root.openAdd()
        else if (code === "choose-channel")
            root.chooseChannels()
        else if (code === "connect")
            Bench.connectAll()
        else if (code === "set-limits")
            roles.limitsOf(Bench.todo.name)
    }

    function usable(item) {
        return item && item.visible && item.enabled
    }

    function findLast() {
        return roles.lastStop() ?? (grid.visible ? grid : root.firstItem)
    }

    // The body shows the focused control: the page scrolls to it.
    function reveal(item) {
        if (!item || !holds(column, item))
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
        if (root.inRun && held && !root.usable(held) && (!root.focused || root.holds(root.focused, roles.cards))) {
            root.heldFocus = null
            root.focusMain()
        }
    }

    onFocusedChanged: {
        if (root.holds(roles.cards, root.focused))
            root.heldFocus = root.focused
        else if (root.focused && !root.holds(root.focused, roles.cards))
            root.heldFocus = null
        root.lastItem = root.findLast()
        root.reveal(root.focused)
    }
    Component.onCompleted: {
        roles.sync()
        root.lastItem = root.findLast()
    }

    Keys.onEscapePressed: event => { event.accepted = keys.handle(event) }
    Keys.onTabPressed: event => {
        const next = root.focused ? root.focused.nextItemInFocusChain(true) : null
        if (root.nextItem && next && !root.holds(root, next)) {
            root.nextItem.forceActiveFocus(Qt.TabFocusReason)
            event.accepted = true
        }
    }
    Keys.onBacktabPressed: event => {
        const before = root.focused ? root.focused.nextItemInFocusChain(false) : null
        if (root.prevItem && before && !root.holds(root, before)) {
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
        onTriggered: root.now = Bench.now()
    }

    Connections {
        target: Bench
        function onActiveChanged() {
            if (!Bench.active) {
                // The bench is being reopened: what was open on the old one goes, and the focus comes back here.
                root.closeOverlays = true
                popups.closeAll()
            } else if (root.closeOverlays) {
                root.closeOverlays = false
                Qt.callLater(root.focusMain)
            }
        }
        function onRefused(action, code, detail) {
            if (action === "setShowSimulated" || action === "open" || action === "leave")
                return
            const sentence = Messages.bench(code, detail)
            if (popups.refuse(action, code, detail, sentence))
                return
            refusal.show(action, code, detail)
        }
    }

    BenchRefusal {
        id: refusal
    }

    // The column is at most `contentMaxWidth` wide and centred in the area right of the side bar.
    ColumnLayout {
        spacing: 0
        x: Math.max(Theme.space6, (root.width - width) / 2)
        y: Theme.contentPadding
        width: Math.min(root.width - Theme.space6 * 2, Theme.contentMaxWidth)
        height: root.height - Theme.contentPadding

        BenchHeader {
            id: header
            prevItem: root.prevItem
            inRun: root.inRun
            reasons: root.reasons
            unlimited: root.unlimited
            away: root.away
            gridItem: root.grid
            onOverviewRequested: root.goTo("overview") // lint-ok: code, not shown
            onMainActionRequested: root.mainAction()
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space5
        }

        BenchChecklist {
            id: checklist
            inRun: root.inRun
            onStepPicked: name => root.goToStep(name)
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space3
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

                BenchBanners {
                id: banners
                    message: root.message
                    notSafe: root.notSafe
                    notSafeBanner: root.notSafeBanner
                    noDriver: root.noDriver
                    onMessageClosed: refusal.dismiss()
                    Layout.fillWidth: true
                }
                BenchInstruments {
                    id: instruments
                    inRun: root.inRun
                    now: root.now
                    noDriver: root.noDriver
                    onActivated: index => root.activate(index)
                    onRemoveAsked: index => popups.dialogs.askRemove(Bench.instruments[index])
                    onMenuAsked: (index, where) => popups.dialogs.openMenu(Bench.instruments[index], instruments.grid.cardAt(index), where)
                    onAddRequested: root.openAdd()
                    onLeftEdge: root.enterSidebar()
                    onDownEdge: roles.focusBelow()
                    Layout.fillWidth: true
                }
                BenchRoles {
                    id: roles
                    inRun: root.inRun
                    onWarnRequested: role => popups.warnFor(role)
                    Layout.fillWidth: true
                }
            }
        }
    }

    BenchDialogs {
        id: popups
        anchors.fill: parent
        onInstrumentAdded: name => {
            refusal.dismiss()
            Qt.callLater(() => root.focusInstrument(name))
        }
        onInstrumentChanged: name => Qt.callLater(() => name !== "" ? root.focusInstrument(name) : root.focusMain())
        onLimitsRequested: role => Qt.callLater(() => roles.limitsOf(role))
    }
}
