pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls

// The form's channels: a row for each role of the experiment. A role of one channel has the box of the channels
// the bench offers; an optional one offers "None" first; a list has a heading ("Sources (0 to 6)"), a row for each
// pick with its settings, how it ends and a remove button, and "Add a <kind>" under them while the list has room and
// a channel is free. One channel never fills two roles: a box offers only what no other pick has. The card draws what
// `Run` gives (`roles`, `picks`, `hidden`, `problems`) and says what the person did through signals.
Rectangle {
    id: root
    objectName: "runRolesCard"

    property string title: qsTr("Channels")
    // `Run.experiment.roles`, `Run.picks` (role -> picks), `Run.hidden`, `Run.problems`
    property var roles: []
    property var picks: ({})
    property var hidden: []
    property var problems: ({})
    // the bench's roles (`Bench.roles`): which channel is held, and at what
    property var benchRoles: []
    property bool locked: false
    // Only an experiment with something to choose has the card: a list, an optional role, or settings.
    readonly property bool wanted: root.roles.some(role => role.shape !== "one" || role.settings.length > 0)
    // every channel a pick takes now, whichever role it is in
    readonly property var taken: {
        const found = []
        for (const name of Object.keys(root.picks))
            for (const pick of root.picks[name])
                found.push(pick.channel)
        return found
    }

    signal addRequested(string role, string channel)
    signal removeRequested(string role, int index)
    signal moveRequested(string role, int from, int to)
    signal channelChosen(string role, int index, string channel)
    signal settingEdited(string role, int index, string name, var value)
    signal endingChosen(string role, int index, string ending)

    // the picks of `role`
    function picksOf(role) {
        return root.picks[role.name] ?? []
    }

    // the channels `role` offers that no other pick takes, and the one `pick` has (so its box keeps it)
    function choicesFor(role, pick) {
        return role.offered.filter(item => (pick && item.channel === pick.channel) || !root.taken.includes(item.channel))
    }

    // the first channel of the list `role` offers that nothing has, or ""
    function freeChannel(role) {
        return root.choicesFor(role, null)[0]?.channel ?? ""
    }

    function heldOf(pick) {
        if (!pick)
            return null
        return root.benchRoles.find(item => item.channel === pick.channel && item.held)?.held ?? null
    }

    implicitHeight: column.implicitHeight + Theme.space4 * 2
    implicitWidth: Theme.cardMinWidth
    visible: root.wanted
    radius: Theme.radiusLarge
    color: Theme.surfaceCard
    border.width: Theme.borderWidth
    border.color: Theme.divider
    Layout.fillWidth: true
    Layout.minimumWidth: 0
    Layout.alignment: Qt.AlignTop
    Accessible.role: Accessible.Grouping
    Accessible.name: title

    ColumnLayout {
        id: column
        x: Theme.space4
        y: Theme.space4
        width: parent.width - Theme.space4 * 2
        spacing: Theme.space4

        AppLabel {
            text: root.title
            role: "name"
            elide: Text.ElideRight
            Layout.fillWidth: true
            Layout.minimumWidth: 0
        }
        Repeater {
            model: root.roles

            ColumnLayout {
                id: block

                required property var modelData

                readonly property var role: block.modelData
                readonly property bool listed: block.role.shape === "list"
                readonly property var mine: root.picksOf(block.role)
                readonly property var problem: block.listed ? root.problems[block.role.name] : undefined
                // a list has room while below its largest count (no largest: always)
                readonly property bool below: block.listed && (block.role.max === null || block.role.max < 0 || block.mine.length < block.role.max)
                // ... and "Add" works while a channel is free; none free, it stays and says why
                readonly property bool room: block.below && root.freeChannel(block.role) !== ""

                objectName: "roleBlock"
                spacing: Theme.space2
                Layout.fillWidth: true
                Layout.minimumWidth: 0

                AppLabel {
                    objectName: "roleHeading"
                    visible: block.listed
                    text: ExperimentWords.listHeading(block.role)
                    role: "strong"
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                }
                Repeater {
                    // one row for each pick of a list; one row, picked or not, for a role of one channel
                    model: block.listed ? block.mine.length : 1

                    RunPickRow {
                        id: row

                        role: block.role
                        pick: block.mine[row.index] ?? null
                        choices: root.choicesFor(block.role, row.pick)
                        hidden: root.hidden
                        problems: root.problems
                        held: root.heldOf(row.pick)
                        locked: root.locked
                        count: block.mine.length
                        onChannelChosen: channel => root.channelChosen(block.role.name, row.index, channel)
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
                        onEndingChosen: ending => root.endingChosen(block.role.name, row.index, ending)
                    }
                }
                AppLabel {
                    objectName: "listProblem"
                    visible: block.problem !== undefined && block.problem.code !== "not-on-bench"
                    text: block.problem !== undefined ? ExperimentWords.roleProblem(block.problem, block.role) : ""
                    role: "small"
                    color: Theme.danger
                    wrap: true
                    Layout.fillWidth: true
                    Layout.preferredWidth: 0
                    Layout.minimumWidth: 0
                }
                AppDashedCard {
                    id: add
                    objectName: "pickAdd"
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
                    objectName: "pickAddReason"
                    visible: block.below && !block.room && !root.locked
                    text: ExperimentWords.noFreeChannel()
                    role: "detail"
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                }

                // The row `index` of this list takes focus (after a pick was added or moved): its box.
                function focusRow(index) {
                    const rows = block.rows()
                    if (index >= 0 && index < rows.length)
                        rows[index].channelBox.field.forceActiveFocus(Qt.TabFocusReason)
                }

                // A pick was removed: focus goes to the pick now in its place, else the one before, else "Add".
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
}
