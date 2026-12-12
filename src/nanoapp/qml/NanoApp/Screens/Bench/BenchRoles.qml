pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge
import NanoApp.Screens

// The roles of this project: a card for each role, a block for each list role, and where the focus goes among them.
// Reads `Bench`; the screen keeps the dialogs, so a request to work without limits goes out as a signal.
ColumnLayout {
    id: root

    // A run has the instruments: the cards are off then.
    required property bool inRun
    readonly property alias cards: cards
    readonly property Item roleCards: cardRepeater
    readonly property Item listBlocks: listRepeater
    readonly property alias need: rolesNeed
    // A channel box's list is open: its keys are the only ones that act.
    readonly property bool choosing: {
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
    // Where focus goes once a list's channel has moved (`moveTarget`) or gone (`removedFrom`).
    property var moveTarget: null
    property string removedFrom

    // A card asks to work without limits on `role`.
    signal warnRequested(string role)

    // The layout adds its spacing even when it is empty, so it is shown only when a child is (a child's own
    // `visible` is false while the layout is hidden, so they are not read here).
    visible: Bench.active || Bench.roles.length > 0 || rolesNeed.text !== ""
    spacing: Theme.space3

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

    function sync() {
        root.syncRoles()
        root.syncLists()
    }

    function usable(item) {
        return item && item.visible && item.enabled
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

    function focusCard(index, reason) {
        const card = cardRepeater.itemAt(index) as BenchChannelCard
        if (!card)
            return false
        card.choice.field.forceActiveFocus(reason ?? Qt.TabFocusReason)
        return true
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

    // The focus goes to the first channel box that has no channel; false when there is no box at all.
    function chooseChannels() {
        const index = firstUnbound()
        if (root.focusCard(index >= 0 ? index : 0))
            return true
        // Only a list has none yet: its box.
        const empty = Object.keys(Bench.lists).find(name => Bench.lists[name].count === 0)
        if (empty !== undefined && root.listBox(empty)) {
            root.listBox(empty).forceActiveFocus(Qt.TabFocusReason)
            return true
        }
        return false
    }

    // The place, among the cards, of the first role that has no channel; -1 when none lacks one.
    function firstUnbound() {
        for (let i = 0; i < roleModel.count; i++) {
            if (roleModel.get(i).entry.channel === "")
                return i
        }
        return -1
    }

    // The focus goes to the first limit field of `role`; false when it has none to show.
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

    // The last stop of the cards in Tab order, or null.
    function lastStop() {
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
        return null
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
        function onRolesChanged() { root.syncRoles() }
        function onListsChanged() { root.syncLists() }
        function onDone(action) {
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
    }

    AppLabel {
        visible: Bench.roles.length > 0
        text: qsTr("Roles · this project")
        role: "caps"
        Layout.fillWidth: true
        Layout.topMargin: Theme.space4
    }
    AppLabel {
        id: rolesNeed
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
                onWarnRequested: role => root.warnRequested(role)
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
                onWarnRequested: role => root.warnRequested(role)
            }
        }
    }
}
