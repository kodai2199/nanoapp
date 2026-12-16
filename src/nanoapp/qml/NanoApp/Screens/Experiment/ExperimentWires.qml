pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Screens

// The channels of the experiment's roles, in its Connections section: a row for each role. A role of one
// channel has a box of the channels the instruments offer, named by what each is wired to, and that channel's limits
// under it; an optional one offers "None" first; a list has its heading ("Sources (0 to 6)"), a row for each
// pick with its settings, how it ends and a remove button, and "Add a <kind>" under it while there is room and
// a channel is free. One channel never fills two roles: a box offers only what no other pick has. Draws what
// `Run` gives (`roles`, `picks`, `hidden`, `problems`) and says what the person did through signals.
ColumnLayout {
    id: root
    readonly property alias blocks: blocks

    spacing: Theme.space4
    // `Run.experiment.roles`, `Run.picks` (role -> picks), `Run.hidden`, `Run.problems`
    property var roles: []
    property var picks: ({})
    property var hidden: []
    property var problems: ({})
    // `ExperimentConnections.roles`: the channels that fit each role, with their label and limits
    property var wiring: []
    // the channels a run left on (`Instruments.kept`): `[{channel, kept: {value, unit}}]`
    property var instrumentsRoles: []
    // `Instruments.noLimits`: channel -> {accepted, remaining} for channels without limits their kind needs
    property var noLimits: ({})
    property bool locked: false
    // every channel a pick takes now, whichever role it is in
    readonly property var taken: {
        const found = []
        for (const name of Object.keys(root.picks)) {
            for (const pick of root.picks[name])
                found.push(pick.channel)
        }
        return found
    }

    signal addRequested(string role, string channel)
    signal removeRequested(string role, int index)
    signal moveRequested(string role, int from, int to)
    signal channelChosen(string role, int index, string channel)
    signal settingEdited(string role, int index, string name, var value)
    signal atEndEdited(string role, int index, string value)
    signal noLimitsRequested(string channel)

    // the picks of `role`
    function picksOf(role) {
        return root.picks[role.name] ?? []
    }

    // the channels `role` offers that no other pick takes, and the one `pick` has (so its box keeps it)
    function choicesFor(role, pick) {
        return role.offered.filter(item => (pick && item.channel === pick.channel) || !root.taken.includes(item.channel))
    }

    // the first channel of a list `role` offers that nothing has, or ""
    function freeChannel(role) {
        return root.choicesFor(role, null)[0]?.channel ?? ""
    }

    function candidatesOf(role) {
        return root.wiring.find(item => item.name === role.name)?.candidates ?? []
    }

    function keptOf(pick) {
        if (!pick)
            return null
        return root.instrumentsRoles.find(item => item.channel === pick.channel && item.kept)?.kept ?? null
    }

    Repeater {
        id: blocks
        // a block per role, kept when the roles are read again: a row being edited keeps its focus
        model: root.roles.length

        ColumnLayout {
            id: block

            required property int index

            readonly property var role: root.roles[block.index]
            readonly property string roleName: block.role.name
            readonly property alias headingLabel: headingLabel
            readonly property alias pickRows: rowViews
            readonly property alias listProblem: listProblemLabel
            readonly property alias addButton: add
            readonly property alias addReason: addReason
            readonly property bool listed: block.role.shape === "list"
            readonly property var mine: root.picksOf(block.role)
            readonly property var problem: block.listed ? root.problems[block.role.name] : undefined
            // a list has room while it is below its largest count (no largest: always)
            readonly property bool below: block.listed && (block.role.max === null || block.role.max < 0 || block.mine.length < block.role.max)
            // ... and "Add" works while a channel is free; with none free, it stays and says why
            readonly property bool room: block.below && root.freeChannel(block.role) !== ""

            spacing: Theme.space2
            Layout.fillWidth: true
            Layout.minimumWidth: 0

            AppLabel {
                id: headingLabel
                visible: block.listed
                text: ExperimentWords.listHeading(block.role)
                role: "strong"
                Layout.fillWidth: true
                Layout.minimumWidth: 0
            }
            Repeater {
                id: rowViews
                // one row for each pick of a list; one row, picked or not, for a role of one channel
                model: block.listed ? block.mine.length : 1

                RunPickRow {
                    id: row

                    role: block.role
                    pick: block.mine[row.index] ?? null
                    choices: root.choicesFor(block.role, row.pick)
                    candidates: root.candidatesOf(block.role)
                    hidden: root.hidden
                    problems: root.problems
                    kept: root.keptOf(row.pick)
                    noLimits: row.pick ? (root.noLimits[row.pick.channel] ?? null) : null
                    locked: root.locked
                    count: block.mine.length
                    onChannelChosen: channel => root.channelChosen(block.role.name, row.index, channel)
                    onNoLimitsRequested: root.noLimitsRequested(row.channel)
                    onRemoveRequested: {
                        const at = row.index
                        root.removeRequested(block.role.name, at)
                        Qt.callLater(block.settleAfterRemove, at)
                    }
                    onMoveRequested: by => {
                        const at = row.index
                        root.moveRequested(block.role.name, at, at + by)
                        Qt.callLater(block.focusRow, at + by)
                    }
                    onSettingEdited: (name, value) => root.settingEdited(block.role.name, row.index, name, value)
                    onAtEndEdited: value => root.atEndEdited(block.role.name, row.index, value)
                }
            }
            AppLabel {
                id: listProblemLabel
                objectName: "listProblem"
                visible: block.problem !== undefined && block.problem.code !== "not-on-instruments"
                text: block.problem !== undefined ? Messages.said(block.problem) : ""
                role: "small"
                color: Theme.danger
                wrap: true
                Layout.fillWidth: true
                Layout.preferredWidth: 0
                Layout.minimumWidth: 0
            }
            AppDashedCard {
                id: add
                visible: block.below
                enabled: !root.locked && block.room
                text: ExperimentWords.addPick(block.role)
                implicitHeight: Theme.controlHeight
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                onClicked: {
                    const at = block.mine.length
                    root.addRequested(block.role.name, root.freeChannel(block.role))
                    Qt.callLater(block.focusRow, at)
                }
            }
            AppLabel {
                id: addReason
                visible: block.below && !block.room && !root.locked
                text: ExperimentWords.noFreeChannel()
                role: "detail"
                Layout.fillWidth: true
                Layout.minimumWidth: 0
            }

            // the row `index` of a list takes the focus (after a pick was added or moved): its box
            function focusRow(index) {
                const rows = block.rows()
                if (index >= 0 && index < rows.length)
                    rows[index].channelBox.field.forceActiveFocus(Qt.TabFocusReason)
            }

            // a pick was removed: the focus goes to the pick now in its place, else the one before, else "Add"
            function settleAfterRemove(index) {
                const rows = block.rows()
                const next = rows[Math.min(index, rows.length - 1)]
                if (next)
                    next.channelBox.field.forceActiveFocus(Qt.TabFocusReason)
                else if (add.visible)
                    add.forceActiveFocus(Qt.TabFocusReason)
            }

            function rows() {
                const found = []
                for (const child of block.children) {
                    if (child.objectName === "pickRow" && child.visible)
                        found.push(child)
                }
                return found.sort((a, b) => a.index - b.index)
            }
        }
    }
}
