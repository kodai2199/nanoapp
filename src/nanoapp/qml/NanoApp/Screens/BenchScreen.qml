pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The bench: the header with its state and main action, then the instruments of this PC and the channels
// of this group. It shows what `Bench` says and passes what is typed or clicked back; it decides nothing.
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
    readonly property Item focused: Window.window ? Window.window.activeFocusItem : null
    // Where the focus is: "overlay", "grid", "card" or "other"; the status line follows it.
    readonly property string section: overlayOpen ? "overlay"  // lint-ok: a code or a format, not shown
        : holds(grid, focused) ? "grid" : holds(cards, focused) ? "card" : "other"  // lint-ok: a code or a format, not shown
    readonly property Item firstItem: zeroButton.visible && zeroButton.enabled ? zeroButton
        : mainButton.visible ? mainButton : grid.visible ? grid : null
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
    readonly property var reasons: BenchWords.waitingTexts(Bench.waiting, Bench.instruments, Bench.roles)
    // What the focused item is, by the name of the control (or of the component around it).
    readonly property string focusKind: kindOf(focused)
    // A channel box's list is open: its keys are the only ones that act.
    readonly property bool cardChoosing: {
        for (let i = 0; i < cardRepeater.count; i++) {
            if ((cardRepeater.itemAt(i) as BenchChannelCard)?.choosing)
                return true
        }
        return false
    }
    readonly property var hints: {
        const find = { keys: [KeyLabels.ctrlK], label: qsTr("find") }
        const groups = { keys: [KeyLabels.esc], label: qsTr("groups") }
        const add = { keys: [KeyLabels.ctrlI], label: qsTr("add instrument") }
        const tab = { keys: [KeyLabels.tab], label: qsTr("next field") }
        const pick = [{ keys: KeyLabels.vertical, label: qsTr("move") }, { keys: [KeyLabels.enter], label: qsTr("choose") },
                      { keys: [KeyLabels.esc], label: qsTr("close") }]
        if (section === "overlay") {
            if (zeroing.opened)
                return zeroing.stuck ? [{ keys: [KeyLabels.tab], label: qsTr("next") }, { keys: [KeyLabels.enter], label: qsTr("choose") }] : []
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
            return keys.concat([find, groups])
        }
        if (section === "card") {
            const what = enterLabel(focusKind)
            return (what === "" ? [tab] : [tab, { keys: [KeyLabels.enter], label: what }]).concat([add, find, groups])
        }
        return Bench.active ? [add, find, groups] : [find, groups]
    }
    readonly property bool canZero: Bench.roles.some(entry => entry.channel !== ""
        && Bench.instruments.some(item => item.name === entry.channel.split(":")[0] && item.state === "connected"))
    readonly property var notSafe: !Bench.active || Bench.closing || Bench.stuck || Bench.zeroing ? [] : Bench.notSafe

    signal enterSidebar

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

    // The model follows the list of roles by name: a role that stays keeps its card (and what is typed
    // in it), whatever appears, goes or moves around it.
    function syncRoles() {
        const roles = Bench.roles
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

    function openAdd() {
        if (Bench.active && !root.overlayOpen)
            addSheet.open()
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

    function focusCard(index, reason) {
        const card = cardRepeater.itemAt(index) as BenchChannelCard
        if (!card)
            return false
        card.choice.field.forceActiveFocus(reason ?? Qt.TabFocusReason)
        return true
    }

    function chooseChannels() {
        const index = roleModel.count > 0 ? Bench.roles.findIndex(entry => entry.channel === "") : -1
        if (!root.focusCard(index >= 0 ? index : 0))
            root.focusMain()
    }

    function limitsOf(role) {
        const index = Bench.roles.findIndex(entry => entry.name === role)
        const card = index >= 0 ? cardRepeater.itemAt(index) as BenchChannelCard : null
        if (card && card.firstLimit)
            card.firstLimit.field.forceActiveFocus(Qt.TabFocusReason)
    }

    function activate(index) {
        const item = Bench.instruments[index]
        if (!item)
            root.openAdd()
        else if (item.status === "ok")
            dialogs.openMenu(item, grid.cardAt(index), Qt.point(grid.cardAt(index).width / 2, grid.cardAt(index).height))
        else
            Bench.connectInstrument(item.name)
    }

    function mainAction() {
        if (Bench.nextStep === "add-instrument")
            root.openAdd()
        else if (Bench.nextStep === "choose-channels")
            root.chooseChannels()
        else if (Bench.nextStep === "connect")
            Bench.connectAll()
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

    onFocusedChanged: {
        root.lastItem = root.findLast()
        root.reveal(root.focused)
    }
    Component.onCompleted: {
        root.syncRoles()
        root.lastItem = root.findLast()
    }

    // Esc stops the walk of the focused channel; else it goes on (a field with unsaved text took it already).
    Keys.onEscapePressed: event => {
        const card = root.cardOf(root.focused)
        event.accepted = card !== null && card.entry.walking
        if (event.accepted)
            Bench.stop(card.entry.name)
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

    ListModel {
        id: roleModel
        dynamicRoles: true
    }

    Connections {
        target: Bench
        function onRolesChanged() { root.syncRoles() }
        function onActiveChanged() { root.message = "" }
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
            objectName: "benchHeader"
            initials: Users.users.find(user => user.folder === Shell.user)?.initials ?? ""
            crumbs: [Shell.userName, Shell.group.split("/").join(" / ")]
            title: qsTr("Bench")
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space5

            detail: AppStateDot {
                objectName: "benchStatus"
                maxLines: 1
                status: Bench.opening ? "busy" : Bench.ready && root.unlimited.length === 0 ? "ok" : "warn"
                text: {
                    if (Bench.opening)
                        return qsTr("Opening the bench…")
                    if (Bench.ready) {
                        const bound = Bench.roles.filter(entry => entry.channel !== "")
                            .map(entry => qsTr("%1 %2").arg(entry.name).arg(BenchWords.channelName(entry.channel))).join(", ")
                        if (bound === "")
                            return qsTr("Ready")
                        if (root.unlimited.length === 0)
                            return qsTr("Ready · %1 · limits set").arg(bound)
                        return root.unlimited.length === Bench.roles.filter(entry => entry.channel !== "").length
                            ? qsTr("Ready · %1 · no limits, accepted").arg(bound)
                            : qsTr("Ready · %1 · %2 without limits").arg(bound).arg(root.unlimited.map(entry => entry.name).join(", "))
                    }
                    return root.reasons.length > 0 ? qsTr("Not ready · %1").arg(root.reasons.join(" · ")) : qsTr("Not ready")
                }
                Layout.fillWidth: true
            }

            AppButton {
                id: zeroButton
                objectName: "zeroButton"
                text: qsTr("Outputs to zero")
                large: true
                enabled: root.canZero && !Bench.zeroing
                busy: Bench.zeroing
                KeyNavigation.backtab: root.prevItem
                onClicked: Bench.zero()
            }
            AppButton {
                id: mainButton
                objectName: "mainButton"
                visible: Bench.nextStep !== ""
                text: Bench.nextStep === "add-instrument" ? qsTr("Add instrument")
                    : Bench.nextStep === "choose-channels" ? qsTr("Choose channels") : qsTr("Connect")
                variant: "accent"
                large: true
                keys: Bench.nextStep === "add-instrument" ? [KeyLabels.ctrlI] : Bench.nextStep === "connect" ? [KeyLabels.enter] : []
                onClicked: root.mainAction()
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
                    text: root.notSafe.map(item => BenchWords.notSafe(item)).join("; ")
                    actionLabel: qsTr("Try again")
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
                    title: qsTr("No driver to choose from")
                    text: qsTr("A driver is a plugin that knows how to talk to one kind of instrument. NanoApp looks for plugins in %1.")
                        .arg(Bench.pluginFolders.join(", "))
                    Layout.fillWidth: true
                    Layout.preferredHeight: implicitHeight + Theme.space6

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
                        { title: qsTr("Choose channels"), text: qsTr("Say which channel each role of the group uses."), state: "todo" },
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
                    readonly property int rows: Math.max(1, Math.ceil(count / columns))
                    Layout.fillWidth: true
                    minCardWidth: Theme.cardMinWidth - Theme.space4
                    Layout.preferredHeight: rows * Theme.instrumentCardHeight + (rows - 1) * Theme.gridGap + margin * 2
                    Layout.leftMargin: -margin
                    Layout.rightMargin: -margin
                    Layout.topMargin: -margin
                    Layout.bottomMargin: -margin
                    KeyNavigation.tab: null
                    onActivated: index => root.activate(index)
                    onRemoveRequested: index => dialogs.askRemove(Bench.instruments[index])
                    onMenuRequested: (index, where) => {
                        grid.currentIndex = index
                        grid.forceActiveFocus(Qt.MouseFocusReason)
                        dialogs.openMenu(Bench.instruments[index], grid.cardAt(index), where)
                    }
                    onLeftEdge: root.enterSidebar()
                    onDownEdge: root.focusCard(0)
                    delegate: AppInstrumentCard {
                        id: card

                        required property var modelData

                        objectName: "instrumentCard"
                        name: modelData.name
                        tag: modelData.simulated ? qsTr("Simulated") : ""
                        description: BenchWords.instrumentDescription(modelData)
                        address: modelData.address
                        status: modelData.status
                        statusText: BenchWords.instrumentStatus(modelData)
                        channels: modelData.state === "connected" ? modelData.channels.map(item => item.split(":").pop()) : []
                        actionText: modelData.state === "not reachable" || modelData.state === "not responding" ? qsTr("Try again") : ""
                        hasMenu: true
                        menuLabel: qsTr("Instrument menu")
                        onActionClicked: Bench.connectInstrument(modelData.name)
                    }
                    trailing: AppDashedCard {
                        objectName: "addInstrumentCard"
                        text: qsTr("Add instrument")
                        keys: [KeyLabels.ctrlI]
                        implicitHeight: Theme.instrumentCardHeight
                        onClicked: root.openAdd()
                    }
                }

                AppLabel {
                    visible: Bench.roles.length > 0
                    text: qsTr("Channels · this group")
                    role: "caps"
                    Layout.fillWidth: true
                    Layout.topMargin: Theme.space4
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

                    Repeater {
                        id: cardRepeater
                        model: roleModel

                        BenchChannelCard {
                            required property var model

                            entry: model.entry
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.alignment: Qt.AlignTop
                            Layout.minimumWidth: 0
                            onWarnRequested: role => {
                                root.warnRole = role
                                warning.error = ""
                                root.warnRefused = false
                                Bench.warn(role)  // a refusal comes back at once (onRefused): then there is nothing to read
                                if (!root.warnRefused)
                                    warning.open()
                            }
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
