pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Screens
import NanoApp.Bridge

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

    // the plan of the picks' settings (`Run.picksLayout`) at this width; the bridge reads `hidden`, `picks` and `roles` for it
    function planFor(width: int, ...follows): var {
        return Run.picksLayout(width, picks, hidden, root.roles)
    }
    // planned for what a pick's box leaves inside it: two boxes a row, each padded space2 a side
    readonly property var plan: root.planFor(Math.max(0, Math.floor(root.width) - Theme.space2 * 4), root.hidden, root.picks, root.roles)
    // each pick's heading of it by field name (`aux[0]`, or the role's name), and its column when a row holds two
    readonly property var planOf: root.plan.rows.reduce((found, row) => Object.assign(found, ...row.map(heading => ({ [heading.name]: heading }))), {})
    readonly property var columnOf: root.plan.rows.filter(row => row.length > 1).reduce((found, row) => Object.assign(found, ...row.map((heading, at) => ({ [heading.name]: at }))), {})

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
            // a channel gone is said by its pick's row; one dropped from a run taken back has no row
            readonly property bool unsaid: block.problem !== undefined && (block.problem.code !== "not-on-instruments"
                || block.mine.every(pick => block.role.offered.some(item => item.channel === pick.channel)))
            // a list has room while it is below its largest count (no largest: always)
            readonly property bool below: block.listed && ((block.role.max ?? -1) < 0 || block.mine.length < block.role.max)
            // where each pick stands in the grid: its line, and its column when it shares the line
            readonly property var spots: {
                const found = []
                let row = -1
                for (let i = 0; i < (block.listed ? block.mine.length : 1); i++) {
                    const column = root.columnOf[block.listed ? block.roleName + "[" + i + "]" : block.roleName] ?? -1
                    row += column === 1 ? 0 : 1
                    found.push({ row: row, column: column })
                }
                return found
            }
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
            }
        // picks in rows: two side by side when their plans are half (`Run.picksLayout`), the hairline between
        GridLayout {
            id: pickGrid
            columns: 3
            columnSpacing: 0
            rowSpacing: Theme.space2
            Layout.fillWidth: true
            Layout.minimumWidth: 0

                Repeater {
                    id: rowViews
                    // one row for each pick of a list; one row, picked or not, for a role of one channel
                    model: block.listed ? block.mine.length : 1

                    RunPickRow {
                        id: row

                        // its column when it shares a line with another pick (0 or 1), else -1
                        readonly property int column: block.spots[row.index]?.column ?? -1
                        // a half pick is half the card's width even with no pick beside it (L3)
                        readonly property bool wide: row.column < 0 && !(row.plan.half ?? false)
                        readonly property real halfWidth: (root.width - Theme.space7) / 2  // the card's, not the grid's: a lone half pick would shrink it
                        plan: root.planOf[row.field] ?? ({ cells: 0, lines: [], drawing: null })
                        Layout.row: block.spots[row.index]?.row ?? row.index
                        Layout.column: row.column === 1 ? 2 : 0
                        Layout.columnSpan: row.wide ? 3 : 1
                        Layout.preferredWidth: row.wide ? -1 : row.halfWidth
                        Layout.fillWidth: row.wide || row.column >= 0  // a lone half pick stays half
                        Layout.alignment: Qt.AlignTop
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

            Repeater {
                model: block.spots.filter(spot => spot.column === 1)

                Item {
                    required property var modelData

                    implicitWidth: Theme.space7
                    Layout.row: modelData.row
                    Layout.column: 1
                    Layout.fillHeight: true

                    Rectangle {
                        width: Theme.borderWidth
                        height: parent.height
                        anchors.horizontalCenter: parent.horizontalCenter
                        color: Theme.divider
                    }
                }
            }
        }
            AppMessageLine {
                id: listProblemLabel
                objectName: "listProblem"
                visible: block.unsaid
                text: block.problem !== undefined ? Messages.said(block.problem) : ""
                role: "small"
                Layout.preferredWidth: 0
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
                for (const child of pickGrid.children) {
                    if (child.objectName === "pickRow" && child.visible)
                        found.push(child)
                }
                return found.sort((a, b) => a.index - b.index)
            }
        }
    }
}
