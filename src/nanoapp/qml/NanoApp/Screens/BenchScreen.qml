pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The bench: the header with its state and main action, then the instruments of this PC and the channels
// of this project. It shows what `Bench` says and passes what is typed or clicked back; it decides nothing.
FocusScope {
    id: root
    objectName: "benchScreen"

    // Tab order across the frame: where Tab goes from the last stop, and where Shift+Tab goes from the first.
    property Item prevItem
    property Item nextItem
    readonly property alias grid: grid
    readonly property alias body: body
    readonly property bool overlayOpen: addSheet.opened || dialogs.opened || warning.opened || zeroing.opened
    readonly property bool leaving: zeroing.opened
    // A run has the instruments (the core's `lent`): what it would refuse "in-run" is shown disabled, in one place.
    readonly property bool inRun: Bench.lent
    // The last control of the cards that had the focus: when a run disables it the focus goes to the main item.
    property Item heldFocus
    readonly property Item focused: Window.window ? Window.window.activeFocusItem : null
    // Where the focus is: "overlay", "grid", "card" or "other"; the status line follows it.
    readonly property string section: overlayOpen ? "overlay"  // lint-ok: a code or a format, not shown
        : holds(grid, focused) ? "grid" : holds(cards, focused) ? "card" : "other"  // lint-ok: a code or a format, not shown
    readonly property Item firstItem: header.firstLink ?? (zeroButton.visible && zeroButton.enabled ? zeroButton
        : mainButton.visible ? mainButton : grid.visible ? grid : null)
    property Item lastItem
    readonly property int instrumentCount: Bench.instruments.length
    readonly property var current: Bench.instruments[grid.currentIndex]
    readonly property bool noDriver: Bench.active && Bench.drivers.length === 0
        && Bench.instruments.length === 0
    // A message that is not a field's: the last refusal.
    property string message
    // True while `Bench.warn` is called and the core refused it: no dialog then.
    property bool warnRefused: false
    // The bound roles that work without limits.
    readonly property var unlimited: Bench.roles.filter(entry => entry.channel !== "" && entry.accepted)
    // The role whose warning is open.
    property string warnRole
    readonly property var warnEntry: Bench.roles.find(entry => entry.name === warnRole)
    readonly property var reasons: BenchWords.waitingTexts(Bench.waiting, Bench.instruments, Bench.roles, Bench.lists)
    // What the focused item is, by the name of the control (or of the component around it).
    readonly property string focusKind: kindOf(focused)
    // A channel box's list is open: its keys are the only ones that act.
    readonly property bool cardChoosing: {
        for (let i = 0; i < cardRepeater.count; i++) {
            if ((cardRepeater.itemAt(i) as BenchChannelCard)?.choosing)
                return true
        }
        for (let i = 0; i < listRepeater.count; i++) {
            if ((listRepeater.itemAt(i) as BenchListRole)?.choosing)
                return true
        }
        return false
    }
    readonly property var hints: {
        const find = { keys: [KeyLabels.ctrlK], label: qsTr("find") }
        const projects = { keys: [KeyLabels.esc], label: qsTr("overview") }
        const add = { keys: [KeyLabels.ctrlI], label: qsTr("add instrument") }
        const tab = { keys: [KeyLabels.tab], label: qsTr("next field") }
        const pick = [{ keys: KeyLabels.vertical, label: qsTr("move") }, { keys: [KeyLabels.enter], label: qsTr("choose") },
                      { keys: [KeyLabels.esc], label: qsTr("close") }]
        if (section === "overlay") {
            if (zeroing.opened)
                return zeroing.stuck || zeroing.waiting ? [{ keys: [KeyLabels.tab], label: qsTr("next") }, { keys: [KeyLabels.enter], label: qsTr("choose") }] : []
            if (addSheet.opened) {
                if (addSheet.choosing)
                    return pick
                const close = { keys: [KeyLabels.esc], label: qsTr("close") }
                const what = enterLabel(focusKind)
                if (focusKind === "addCancel")
                    return [tab, { keys: [KeyLabels.enter, KeyLabels.esc], label: qsTr("close") }]
                return what === "" ? [tab, close] : [tab, { keys: [KeyLabels.enter], label: what }, close]
            }
            return [{ keys: [KeyLabels.tab], label: qsTr("next") }, { keys: [KeyLabels.enter], label: qsTr("choose") },
                    { keys: [KeyLabels.esc], label: qsTr("cancel") }]
        }
        if (cardChoosing)
            return pick
        if (section === "grid") {
            const picked = current
            const keys = [{ keys: KeyLabels.arrows, label: qsTr("move") },
                          { keys: [KeyLabels.enter], label: !picked ? qsTr("add") : picked.status === "ok" ? qsTr("menu") : qsTr("connect") },
                          add]
            if (picked)
                keys.push({ keys: [KeyLabels.del], label: qsTr("remove") })
            return keys.concat([find, projects])
        }
        if (section === "card") {
            const what = enterLabel(focusKind)
            return (what === "" ? [tab] : [tab, { keys: [KeyLabels.enter], label: what }]).concat([add, find, projects])
        }
        return Bench.active ? [add, find, projects] : [find, projects]
    }
    // The bridge's clock (`Bench.now()`): "Preparing the driver" counts from `since` on it. It ticks only while
    // some instrument is preparing and the screen is shown.
    readonly property bool preparing: Bench.instruments.some(item => item.state === "preparing")
    property real now: Bench.now()
    readonly property var notSafe: !Bench.active || Bench.closing || Bench.stuck || Bench.zeroing ? [] : Bench.notSafe
    readonly property var notSafeBanner: BenchWords.notSafeBanner(notSafe, Bench.roles)
    // The channels the bench set away from zero.
    readonly property var away: BenchWords.awayTexts(Bench.roles)
    // The refusal the banner shows: what was asked, why not, and the bench as it was then.
    property string messageAction
    property string messageCode
    property string messageDetail
    property string messageWorld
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

    // The model follows the roles that have a card of their own (not a list's channels: they are rows of its
    // card) by name: a role that stays keeps its card (and what is typed in it), one that appears, goes or moves
    // around it.
    function syncRoles() {
        const roles = Bench.roles.filter(entry => (entry.index ?? -1) < 0 && Bench.lists[entry.name] === undefined)
        const names = roles.map(entry => entry.name)
        for (let i = roleModel.count - 1; i >= 0; i--) {
            if (!names.includes(roleModel.get(i).entry.name))
                roleModel.remove(i)
        }
        for (let i = 0; i < roles.length; i++) {
            let at = -1
            for (let j = i; j < roleModel.count && at < 0; j++) {
                if (roleModel.get(j).entry.name === roles[i].name)
                    at = j
            }
            if (at < 0)
                roleModel.insert(i, { entry: roles[i] })
            else if (at !== i)
                roleModel.move(at, i, 1)
            else
                roleModel.set(i, { entry: roles[i] })
        }
    }

    // The names of the list roles, kept in step with `Bench.lists`: a block stays (and keeps its focus) while
    // its channels come and go.
    function syncLists() {
        // in the order the experiments declare them (the map itself is alphabetical)
        const names = Object.keys(Bench.lists).sort((a, b) => Bench.lists[a].order - Bench.lists[b].order)
        for (let i = listModel.count - 1; i >= 0; i--) {
            if (!names.includes(listModel.get(i).name))
                listModel.remove(i)
        }
        for (let place = 0; place < names.length; place++) {
            let at = -1
            for (let i = 0; i < listModel.count; i++) {
                if (listModel.get(i).name === names[place])
                    at = i
            }
            if (at < 0)
                listModel.insert(place, { name: names[place] })
            else if (at !== place)
                listModel.move(at, place, 1)
        }
    }

    // The row of the channel of list role `role` at `place`, once the screen has drawn it.
    function memberCard(role, place) {
        for (let i = 0; i < listRepeater.count; i++) {
            const block = listRepeater.itemAt(i) as BenchListRole
            if (block && block.listRole === role)
                return block.memberAt(place)
        }
        return null
    }

    // The box that adds a channel to the list role `role`.
    function listBox(role) {
        for (let i = 0; i < listRepeater.count; i++) {
            const block = listRepeater.itemAt(i) as BenchListRole
            if (block && block.listRole === role)
                return block.addBox.field
        }
        return null
    }

    // Where focus goes once a list's channel has moved (`moveTarget`) or gone (`removedFrom`).
    property var moveTarget: null
    property string removedFrom

    // What a refusal can name: instruments and their states, channels and limits (not the readings).
    function world() {
        return JSON.stringify([Bench.instruments.map(item => [item.name, item.state]),
                               Bench.roles.map(item => [item.name, item.channel, item.limitsState, item.accepted])])
    }

    // The banner goes when its cause is gone: a wait ends, a channel is at zero, an instrument is connected,
    // or what it names changed.
    function causeGone() {
        switch (messageCode) {
        case "busy":
            return !Bench.zeroing && !Bench.roles.some(item => item.walking)
        case "output-not-zero":
            return !Bench.roles.some(item => item.away)
        case "not-connected":
            return Bench.instruments.find(item => item.name === messageDetail)?.state === "connected"
        default:
            return world() !== messageWorld
        }
    }

    function checkMessage() {
        if (message !== "" && causeGone())
            message = ""
    }

    function openAdd() {
        if (Bench.active && !root.overlayOpen && !root.inRun)
            addSheet.open()
    }

    // "Search for instruments": the sheet opens and searches, and one that is open searches again.
    function searchInstruments() {
        if (addSheet.opened)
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
        if (mainButton.visible) {
            mainButton.forceActiveFocus(how)
            return true
        }
        return false
    }

    function focusInstrument(name) {
        const index = Bench.instruments.findIndex(item => item.name === name)
        grid.currentIndex = index >= 0 ? index : 0
        grid.forceActiveFocus(Qt.TabFocusReason)
    }

    // Down from the instruments: the first thing under them, a list role's card (they come first) or a role's.
    function focusBelow() {
        const block = listRepeater.count > 0 ? listRepeater.itemAt(0) as BenchListRole : null
        const first = block ? block.stops().find(item => root.usable(item)) : null
        if (first) {
            first.forceActiveFocus(Qt.TabFocusReason)
            return
        }
        root.focusCard(0)
    }

    function focusCard(index, reason) {
        const card = cardRepeater.itemAt(index) as BenchChannelCard
        if (!card)
            return false
        card.choice.field.forceActiveFocus(reason ?? Qt.TabFocusReason)
        return true
    }

    // The checklist's step: the focus goes where it is done.
    function goToStep(step) {
        if (step === "instruments")
            root.focusMain()
        else if (step === "roles")
            root.chooseChannels()
        else if (!root.limitsOf(Bench.todo.code === "set-limits" ? Bench.todo.name : (Bench.roles[0]?.name ?? "")))
            root.focusMain()
    }

    function chooseChannels() {
        const index = firstUnbound()
        if (root.focusCard(index >= 0 ? index : 0))
            return
        // Only a list has none yet: its box.
        const empty = Object.keys(Bench.lists).find(name => Bench.lists[name].count === 0)
        if (empty !== undefined && root.listBox(empty)) {
            root.listBox(empty).forceActiveFocus(Qt.TabFocusReason)
            return
        }
        root.focusMain()
    }

    // The place, among the cards, of the first role that has no channel; -1 when none lacks one.
    function firstUnbound() {
        for (let i = 0; i < roleModel.count; i++) {
            if (roleModel.get(i).entry.channel === "")
                return i
        }
        return -1
    }

    function limitsOf(role) {
        for (let i = 0; i < cardRepeater.count; i++) {
            const card = cardRepeater.itemAt(i) as BenchChannelCard
            if (card && card.entry.name === role) {
                if (!card.firstLimit)
                    return false
                card.firstLimit.field.forceActiveFocus(Qt.TabFocusReason)
                return true
            }
        }
        // A channel of a list: its row opens its limits.
        const entry = Bench.roles.find(item => item.name === role)
        const row = entry && (entry.index ?? -1) >= 0 ? root.memberCard(entry.role, entry.index) : null
        if (!row)
            return false
        row.asked = true
        Qt.callLater(() => row.focusFirst())
        return true
    }

    // The screen asks to work without limits on `role`: the dialog opens unless the core refuses.
    function warnFor(role) {
        root.warnRole = role
        warning.error = ""
        root.warnRefused = false
        Bench.warn(role) // the refusal comes back once (onRefused): nothing is read
        if (!root.warnRefused)
            warning.open()
    }

    function activate(index) {
        const item = Bench.instruments[index]
        if (root.inRun)
            return
        if (!item)
            root.openAdd()
        else if (item.status === "ok")
            dialogs.openMenu(item, grid.cardAt(index), Qt.point(grid.cardAt(index).width / 2, grid.cardAt(index).height))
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
            root.limitsOf(Bench.todo.name)
    }

    function usable(item) {
        return item && item.visible && item.enabled
    }

    function findLast() {
        for (let i = cardRepeater.count - 1; i >= 0; i--) {
            const card = cardRepeater.itemAt(i) as BenchChannelCard
            const stops = card ? card.stops() : []
            for (let j = stops.length - 1; j >= 0; j--) {
                if (root.usable(stops[j]))
                    return stops[j]
            }
        }
        for (let i = listRepeater.count - 1; i >= 0; i--) {
            const block = listRepeater.itemAt(i) as BenchListRole
            const stops = block ? block.stops() : []
            for (let j = stops.length - 1; j >= 0; j--) {
                if (root.usable(stops[j]))
                    return stops[j]
            }
        }
        return grid.visible ? grid : root.firstItem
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
        if (root.inRun && held && !root.usable(held) && (!root.focused || root.holds(root.focused, cards))) {
            root.heldFocus = null
            root.focusMain()
        }
    }

    onFocusedChanged: {
        if (root.holds(cards, root.focused))
            root.heldFocus = root.focused
        else if (root.focused && !root.holds(root.focused, cards))
            root.heldFocus = null
        root.lastItem = root.findLast()
        root.reveal(root.focused)
    }
    Component.onCompleted: {
        root.syncRoles()
        root.syncLists()
        root.lastItem = root.findLast()
    }

    // Esc stops the walk of the focused channel; else it goes on (a field with unsaved text took it already).
    Keys.onEscapePressed: event => {
        const card = root.cardOf(root.focused)
        event.accepted = card !== null && card.entry.walking
        if (event.accepted)
            card.stopWalk()
    }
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
        objectName: "preparingTimer"
        interval: 1000
        repeat: true
        running: root.preparing && root.visible
        triggeredOnStart: true
        onTriggered: root.now = Bench.now()
    }

    ListModel {
        id: roleModel
        dynamicRoles: true
    }
    ListModel {
        id: listModel
    }

    Connections {
        target: Bench
        function onRolesChanged() { root.syncRoles(); root.checkMessage() }
        function onListsChanged() { root.syncLists() }
        function onInstrumentsChanged() { root.checkMessage() }
        function onZeroingChanged() { root.checkMessage() }
        function onDone(action) {
            if (root.message !== "" && action === root.messageAction)
                root.message = ""
            if (action === "removeChannel" && root.removedFrom !== "") {
                const role = root.removedFrom
                root.removedFrom = ""
                Qt.callLater(() => root.listBox(role)?.forceActiveFocus(Qt.TabFocusReason))
            }
            if (action === "moveChannel" && root.moveTarget) {
                const target = root.moveTarget
                root.moveTarget = null
                Qt.callLater(() => root.memberCard(target.role, target.to)?.focusFirst())
            }
        }
        function onActiveChanged() {
            root.message = ""
            if (!Bench.active) {
                // The bench is being reopened: what was open on the old one goes, and the focus comes back here.
                root.closeOverlays = true
                addSheet.close()
                dialogs.closeAll()
                warning.close()
            } else if (root.closeOverlays) {
                root.closeOverlays = false
                Qt.callLater(root.focusMain)
            }
        }
        function onRefused(action, code, detail) {
            if (action === "setShowSimulated" || action === "open" || action === "leave")
                return
            const sentence = Messages.bench(code, detail)
            // A refusal shown inside a sheet or a dialog is shown only there, never behind it as well.
            if (action === "addInstrument" && addSheet.opened) {
                addSheet.refuse(code, detail)
                return
            }
            if (dialogs.refuse(action, sentence))
                return
            if (action === "acceptNoLimits" && code === "too-early") {
                warning.error = sentence
                // The dialog closes itself right after `confirmed`: open it again once that is done.
                Qt.callLater(warning.open)
                return
            }
            if (action === "warn")
                root.warnRefused = true
            root.messageAction = action
            root.messageCode = code
            root.messageDetail = detail
            root.messageWorld = root.world()
            root.message = sentence
        }
    }

    // The column is at most `contentMaxWidth` wide and centred in the area right of the side bar.
    ColumnLayout {
        spacing: 0
        x: Math.max(Theme.space6, (root.width - width) / 2)
        y: Theme.contentPadding
        width: Math.min(root.width - Theme.space6 * 2, Theme.contentMaxWidth)
        height: root.height - Theme.contentPadding

        AppContentHeader {
            id: header
            objectName: "benchHeader"
            wrapTexts: true
            prevItem: root.prevItem
            nextItem: zeroButton.visible && zeroButton.enabled ? zeroButton : mainButton.visible ? mainButton : grid.visible ? grid : null
            initials: Users.users.find(user => user.folder === Shell.user)?.initials ?? ""
            crumbs: [Shell.userName, Messages.projectCrumb(Shell.project)]
            linkedCrumbs: [0, 1]
            onCrumbPicked: index => index === 0 ? Bench.leave() : root.goTo("overview") // lint-ok: code, not shown
            title: qsTr("Bench")
            subtitle: BenchWords.nextText(Bench.todo, Bench.roles)
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space5

            detail: AppStateDot {
                objectName: "benchStatus"
                maxLines: 1
                status: Bench.opening ? "busy" : root.inRun ? "accent" : Bench.ready && root.unlimited.length === 0 && root.away.length === 0 ? "ok" : "warn"
                text: {
                    if (Bench.opening)
                        return qsTr("Opening the bench…")
                    if (Bench.ready || root.inRun) {
                        const bound = Bench.roles.filter(entry => entry.channel !== "")
                        // Never plain "Ready" while a channel is away from zero: the voltage comes first.
                        const parts = [BenchWords.readyWord(root.inRun)]
                        if (root.away.length > 0)
                            parts.push(root.away.join(", "))
                        const held = BenchWords.heldCount(Bench.roles)
                        if (held > 0)
                            parts.push(qsTr("%n channel(s) held", "", held))
                        if (bound.length > 0) {
                            parts.push(root.unlimited.length === 0 ? qsTr("limits set")
                                : root.unlimited.length === bound.length ? qsTr("no limits, accepted")
                                : qsTr("%1 without limits").arg(root.unlimited.map(entry => BenchWords.roleName(entry)).join(", ")))
                        }
                        return parts.join(" · ")
                    }
                    return root.reasons.length > 0 ? qsTr("Not ready · %1").arg(root.reasons.join(" · ")) : qsTr("Not ready")
                }
                Layout.fillWidth: true
            }

            AppButton {
                id: zeroButton
                objectName: "zeroButton"
                text: Bench.zeroing && Bench.zeroRemaining > 0
                    ? qsTr("All outputs to 0 V · %1").arg(BenchWords.estimate(Bench.zeroRemaining)) : qsTr("All outputs to 0 V")
                large: true
                enabled: Bench.canZero && !Bench.zeroing && !root.inRun
                busy: Bench.zeroing
                HoverHandler {
                    id: zeroHover
                }
                AppToolTip {
                    objectName: "zeroReason"
                    text: BenchWords.zeroReason(root.inRun)
                    visible: zeroHover.hovered && !zeroButton.enabled && !Bench.zeroing
                }
                KeyNavigation.backtab: header.lastLink ?? root.prevItem
                onClicked: Bench.zero()
            }
            AppButton {
                id: mainButton
                objectName: "mainButton"
                visible: Bench.todo.code !== ""
                text: BenchWords.nextVerb(Bench.todo.code)
                variant: "accent"
                large: true
                keys: Bench.todo.code === "experiments" || Bench.todo.code === "connect" ? [KeyLabels.enter] : Bench.todo.code === "add-instrument" ? [KeyLabels.ctrlI] : []
                onClicked: root.mainAction()
            }
        }

        RowLayout {
            id: checklist
            objectName: "benchChecklist"
            // On an empty bench the numbered first-use steps below say the same three steps.
            visible: Bench.instruments.length > 0 && Bench.steps.some(item => !item.done)
            spacing: Theme.space2
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space3

            Repeater {
                model: Bench.steps

                AppButton {
                    required property int index
                    required property var modelData

                    objectName: BenchWords.stepName(modelData.name)
                    text: qsTr("%1 %2").arg(index + 1).arg(BenchWords.stepTitle(modelData.name))
                    readonly property string tick: modelData.done ? "check" : "" // lint-ok: an icon name, not shown
                    iconName: tick
                    enabled: !root.inRun
                    onClicked: root.goToStep(modelData.name)
                }
            }
        }

        AppScroller {
            id: body
            objectName: "benchBody"
            contentHeight: column.height + column.y * 2
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: -column.x
            Layout.rightMargin: -column.x

            ColumnLayout {
                id: column
                x: grid.margin
                y: grid.margin
                width: body.width - grid.margin * 2
                spacing: Theme.space3

                Repeater {
                    model: Bench.problems

                    AppMessage {
                        required property var modelData

                        objectName: "benchProblem"
                        tone: "warning"
                        text: BenchWords.problem(modelData)
                        Layout.fillWidth: true
                    }
                }
                AppMessage {
                    objectName: "benchMessage"
                    visible: root.message !== ""
                    tone: "error"
                    text: root.message
                    closeLabel: qsTr("Close")
                    onClosed: root.message = ""
                    Layout.fillWidth: true
                }
                AppMessage {
                    objectName: "notSafeMessage"
                    visible: root.notSafe.length > 0
                    tone: "error"
                    text: root.notSafeBanner.text
                    actionLabel: root.notSafeBanner.back ? qsTr("All outputs to 0 V") : qsTr("Try again")
                    actionButton.objectName: "notSafeAction"
                    onAction: Bench.zero()
                    Layout.fillWidth: true
                }

                AppStateDot {
                    objectName: "openingLine"
                    visible: Bench.opening
                    quiet: true
                    status: "busy"
                    text: qsTr("Opening the bench…")
                    Layout.fillWidth: true
                }

                AppEmptyState {
                    objectName: "noDriver"
                    visible: root.noDriver
                    iconName: "info"
                    title: qsTr("No instrument models to choose from")
                    text: qsTr("Instrument models come in plugins. NanoApp looks for plugins in %1.")
                        .arg(Bench.pluginFolders.join(", "))
                    Layout.fillWidth: true
                    Layout.preferredHeight: implicitHeight + Theme.space6

                    AppButton {
                        objectName: "refreshButton"
                        text: qsTr("Refresh")
                        onClicked: Bench.reload()
                    }
                    AppButton {
                        objectName: "showSimulated"
                        visible: !Settings.showSimulated
                        text: qsTr("Show simulated instruments")
                        onClicked: Settings.setShowSimulated(true)
                    }
                }

                AppSteps {
                    objectName: "benchSteps"
                    visible: Bench.active && !root.noDriver && Bench.instruments.length === 0
                    Layout.fillWidth: true
                    Layout.maximumWidth: Theme.finderWidth
                    steps: [
                        { title: qsTr("Add an instrument"), text: qsTr("Find one, or give its address."), state: "current" },
                        { title: qsTr("Choose channels"), text: qsTr("Say which channel each role of the project uses."), state: "todo" },
                        { title: qsTr("Set limits"), text: qsTr("The most each channel may be asked for."), state: "todo" }
                    ]
                }

                AppLabel {
                    visible: grid.visible
                    text: qsTr("Instruments · this PC")
                    role: "caps"
                    Layout.fillWidth: true
                }
                AppCardGrid {
                    id: grid
                    objectName: "instrumentGrid"
                    visible: Bench.active && !root.noDriver
                    label: qsTr("Instruments")
                    model: Bench.instruments
                    keyRole: "name"  // lint-ok: the name of a field of the instrument, not text
                    Layout.fillWidth: true
                    minCardWidth: Theme.cardMinWidth - Theme.space4
                    Layout.preferredHeight: contentHeight
                    Layout.leftMargin: -margin
                    Layout.rightMargin: -margin
                    Layout.topMargin: -margin
                    Layout.bottomMargin: -margin
                    KeyNavigation.tab: null
                    onActivated: index => root.activate(index)
                    onRemoveRequested: index => {
                        if (!root.inRun)
                            dialogs.askRemove(Bench.instruments[index])
                    }
                    onMenuRequested: (index, where) => {
                        if (root.inRun)
                            return
                        grid.currentIndex = index
                        grid.forceActiveFocus(Qt.MouseFocusReason)
                        dialogs.openMenu(Bench.instruments[index], grid.cardAt(index), where)
                    }
                    onLeftEdge: root.enterSidebar()
                    onDownEdge: root.focusBelow()
                    delegate: AppInstrumentCard {
                        id: card

                        required property var modelData

                        objectName: "instrumentCard"
                        name: modelData.name
                        tag: modelData.simulated ? qsTr("Simulated") : ""
                badge: BenchWords.inRunTag(root.inRun)
                        description: BenchWords.instrumentDescription(modelData)
                        address: modelData.address
                        status: modelData.status
                        statusText: BenchWords.instrumentStatus(modelData, root.now)
                        statusNote: modelData.needs.length > 0 && (modelData.status === "bad" || modelData.problem !== "")
                            ? BenchWords.needsText(modelData.needs) : ""
                        channels: modelData.state === "connected" && modelData.channelKinds.length === 0 ? modelData.channels.map(item => item.split(":").pop()) : []
                        actionText: modelData.state === "not reachable" || modelData.state === "not responding" ? qsTr("Try again") : ""
                        hasMenu: !root.inRun
                        fullWidth: modelData.state === "connected" && modelData.channelKinds.length > 0
                        rows: Component {
                            BenchChannelRows {
                                instrument: card.modelData
                                locked: root.inRun
                            }
                        }
                        enabled: !root.inRun
                        menuLabel: qsTr("Instrument menu")
                        onActionClicked: Bench.connectInstrument(modelData.name)
                    }
                    trailing: AppDashedCard {
                        objectName: "addInstrumentCard"
                        text: qsTr("Add instrument")
                        keys: [KeyLabels.ctrlI]
                        enabled: !root.inRun
                        // After a full-width card the tile is one line, as wide as it.
                        implicitHeight: grid.trailingWide ? Theme.controlHeight + Theme.space4 : Theme.instrumentCardHeight
                        onClicked: root.openAdd()
                    }
                }

                AppLabel {
                    visible: Bench.roles.length > 0
                    text: qsTr("Roles · this project")
                    role: "caps"
                    Layout.fillWidth: true
                    Layout.topMargin: Theme.space4
                }
                AppLabel {
                    objectName: "rolesNeed"
                    visible: text !== ""
                    text: BenchWords.rolesNeed(Bench.roles, Bench.lists)
                    role: "detail"
                    wrap: true
                    Layout.fillWidth: true
                }
                GridLayout {
                    id: cards

                    objectName: "channelCards"
                    visible: Bench.active
                    columns: width >= Theme.channelCardMinWidth * 2 + Theme.gridGap ? 2 : 1
                    columnSpacing: Theme.gridGap
                    rowSpacing: Theme.gridGap
                    uniformCellWidths: true
                    Layout.fillWidth: true

                    // A list role is one card as wide as two role cards.
                    Repeater {
                        id: listRepeater

                        model: listModel

                        BenchListRole {
                            required property var model

                            listRole: model.name
                            locked: root.inRun
                            Layout.fillWidth: true
                            Layout.columnSpan: cards.columns
                            Layout.alignment: Qt.AlignTop
                            Layout.minimumWidth: 0
                            onMoved: (role, to) => root.moveTarget = { role: role, to: to }
                            onRemoved: role => root.removedFrom = role
                            onWarnRequested: role => root.warnFor(role)
                        }
                    }
                    Repeater {
                        id: cardRepeater

                        model: roleModel

                        BenchChannelCard {
                            required property var model

                            entry: model.entry
                            locked: root.inRun
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.alignment: Qt.AlignTop
                            Layout.minimumWidth: 0
                            onWarnRequested: role => root.warnFor(role)
                        }
                    }
                }
            }
        }
    }

    AddInstrumentSheet {
        id: addSheet
        onAdded: name => {
            root.message = ""
            Qt.callLater(() => root.focusInstrument(name))
        }
    }

    InstrumentDialogs {
        id: dialogs
        onChanged: name => Qt.callLater(() => name !== "" ? root.focusInstrument(name) : root.focusMain())
    }

    NoLimitsDialog {
        id: warning
        role: root.warnRole
        channel: root.warnEntry ? BenchWords.channelName(root.warnEntry.channel) : ""
        remaining: root.warnEntry ? root.warnEntry.warningRemaining : -1
        onSetLimits: role => Qt.callLater(() => root.limitsOf(role))
    }

    ZeroingSheet {
        id: zeroing
    }
}
