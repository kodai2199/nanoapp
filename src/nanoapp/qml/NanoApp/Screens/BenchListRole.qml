pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// A list role of the bench as ONE card: its name, its kind and how many channels it takes, who uses it, then a row
// for each channel in order (BenchListMember) and, at the bottom, the box that adds a channel (or a whole
// instrument) the bench offers. It shows what `Bench` says; the channels move with Alt+Up and Alt+Down.
AppChannelCard {
    id: root

    required property string listRole
    readonly property var block: Bench.lists[root.listRole] ?? ({ kindLabel: "", label: "", min: 0, max: -1, count: 0, neededBy: [], choices: [] })
    // The instruments are on loan to a run: the core would refuse "in-run".
    property bool locked: false
    // The box's rows, rebuilt only when they differ, so a refresh never closes an open list.
    property var choices: []
    readonly property alias addBox: addBox
    // The box's list is open: only its keys act.
    readonly property bool choosing: addBox.field.popup.visible
    readonly property bool full: block.max >= 0 && block.count >= block.max
    readonly property alias members: members
    readonly property alias usedBy: listUsedBy
    readonly property alias shortLine: listShort
    readonly property alias emptyLine: listEmpty
    // The channels whose limit fields are open, by channel: a member's editor belongs to its channel, not to its place.
    property var openChannels: ({})

    // A member moved to place `to`, or taken off (the screen puts the focus back).
    signal moved(string role, int to)
    signal removed(string role)
    // Work without limits asked for the channel of role `role`.
    signal warnRequested(string role)

    function setOpen(channel: string, open: bool): void {
        if (channel === "" || (root.openChannels[channel] === true) === open)
            return
        const next = Object.assign({}, root.openChannels)
        if (open)
            next[channel] = true
        else
            delete next[channel]
        root.openChannels = next
    }

    // A channel taken off forgets its editor: it is closed if it comes back.
    function forgetGone(): void {
        const here = Bench.roles.filter(item => item.role === root.listRole).map(item => item.channel)
        const next = {}
        let changed = false
        for (const channel of Object.keys(root.openChannels)) {
            if (here.includes(channel))
                next[channel] = true
            else
                changed = true
        }
        if (changed)
            root.openChannels = next
    }

    function syncChoices(): void {
        const next = [{ value: "", text: BenchWords.addText(root.block) }]
        for (const item of root.block.choices)
            next.push({ value: item.value, text: BenchWords.choiceText(item, "", Bench.roles), lead: item.instrument })
        if (JSON.stringify(next) !== JSON.stringify(root.choices))
            root.choices = next
    }

    // The row of the channel at `place`, once drawn.
    function memberAt(place: int): BenchListMember {
        return members.itemAt(place) as BenchListMember
    }

    // The controls of the card, in Tab order.
    function stops(): var {
        let found = []
        for (let i = 0; i < members.count; i++)
            found = found.concat((members.itemAt(i) as BenchListMember).stops())
        found.push(addBox.field)
        return found
    }

    objectName: "benchList"
    title: root.block.label
    subtitle: BenchWords.listSubtitle(root.block)
    badge: BenchWords.inRunTag(root.locked)
    badgeName: "inRunLine" // lint-ok: object name, not shown
    onBlockChanged: {
        syncChoices()
        forgetGone()
    }
    Component.onCompleted: syncChoices()

    Connections {
        target: Language

        function onLanguageChanged() {
            root.syncChoices()
        }
    }

    AppLabel {
        id: listUsedBy
        objectName: "listUsedBy"
        visible: root.block.neededBy.length > 0
        text: qsTr("Used by %1").arg(BenchWords.list(root.block.neededBy))
        role: "detail"
        Layout.fillWidth: true
        Layout.topMargin: -Theme.space2
    }
    AppLabel {
        id: listShort
        objectName: "listShort"
        visible: root.block.count > 0 && root.block.count < root.block.min
        text: qsTr("At least %1 needed.").arg(root.block.min)
        color: Theme.warning
        wrap: true
        Layout.fillWidth: true
    }
    ColumnLayout {
        spacing: 0
        Layout.fillWidth: true

        Repeater {
            id: members

            model: root.block.count

            BenchListMember {
                id: row

                required property int index

                listRole: root.listRole
                place: row.index
                locked: root.locked
                openChannels: root.openChannels
                Layout.fillWidth: true
                onOpenRequested: (channel, open) => root.setOpen(channel, open)
                onMoved: (role, to) => root.moved(role, to)
                onRemoved: role => root.removed(role)
                onWarnRequested: role => root.warnRequested(role)
            }
        }
    }
    AppLabel {
        id: listEmpty
        objectName: "listEmpty"
        visible: root.block.count === 0
        text: qsTr("No channel yet.")
        role: "detail"
        Layout.fillWidth: true
    }
    RowLayout {
        spacing: Theme.space3
        Layout.fillWidth: true

        AppComboBox {
            id: addBox

            objectName: "listAdd"
            field.objectName: "listAddBox"
            model: root.choices
            currentValue: ""
            enabled: !root.locked && !root.full && root.block.choices.length > 0
            arrowsOpen: true
            accessibleName: qsTr("Add channel to %1").arg(root.block.label)
            onActivated: value => {
                if (value !== "")
                    Bench.addChannel(root.listRole, value)
                addBox.field.currentIndex = 0
            }
            Layout.preferredWidth: Theme.finderWidth / 2
        }
        AppLabel {
            objectName: "listAddReason"
            text: BenchWords.addReason(root.block, root.locked)
            role: "detail"
            wrap: true
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignVCenter
        }
    }
}
