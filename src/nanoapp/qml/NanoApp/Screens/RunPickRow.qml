pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls

// One pick of a role in the form: the channel it takes (a box of the channels the bench offers, with "None" first
// for an optional role), its settings, how it ends ("At the end: Zero | Hold", only when its channel allows more
// than one ending), and the problems and the kept value under it. A list role's pick is a row of its own with a
// remove button; a role of one channel has its label above. Alt+Up and Alt+Down move a pick of a list, Delete
// removes it. Reads what the form holds, says what the person did through signals; the card wires them to `Run`.
FocusScope {
    id: root

    // the role's declaration: `{name, label, kind, kindLabel, shape, min, max, settings, endings, offered}`
    required property var role
    // its place among the role's picks (0 for a role of one channel)
    required property int index
    // `{channel, settings, atEnd, endingDefault}`, or null (an optional role left at None, a role with no channel)
    property var pick: null
    // the channels this pick may take: the offered ones no other pick has
    property var choices: []
    // names of the fields the form hides (`Run.hidden`), problems by field (`Run.problems`)
    property var hidden: []
    property var problems: ({})
    // what the bench says this pick's channel is kept at (`{value, unit}`), or null
    property var kept: null
    property bool locked: false
    // the first pick of a list is not the last: where Alt+Up and Alt+Down may go
    property int count: 1

    readonly property string roleName: root.role.name
    readonly property bool listed: root.role.shape === "list"
    // what the SDK calls the pick: `sources[1]`, or `gate` for a role of one channel
    readonly property string field: root.listed ? root.role.name + "[" + root.index + "]" : root.role.name
    readonly property string channel: root.pick ? root.pick.channel : ""
    readonly property bool onBench: root.pick === null || root.role.offered.some(item => item.channel === root.channel)
    readonly property var problem: {
        const found = root.problems[root.field]
        if (found !== undefined && !(root.listed && found.code === "not-on-bench"))
            return found
        return root.onBench ? undefined : { code: "not-on-bench", detail: [root.channel] } // lint-ok: a code, not shown
    }
    readonly property var channelModel: {
        const items = root.role.shape === "optional" ? [{ value: "", text: ExperimentWords.noPick() }] : []
        for (const item of root.choices)
            items.push({ value: item.channel, text: ExperimentWords.channelText(item.channel) })
        if (!root.onBench)
            items.push({ value: root.channel, text: ExperimentWords.channelText(root.channel) })
        return items
    }
    // the endings the pick's channel allows, the first its default
    readonly property var endings: root.role.offered.find(item => item.channel === root.channel)?.endings ?? []
    readonly property alias channelBox: channelBox
    readonly property alias roleLabel: roleLabel
    readonly property alias removeButton: removeButton
    readonly property alias settingViews: settingsRepeater
    readonly property alias endingBox: endingBox
    readonly property alias endingChoice: endingChoice
    readonly property alias keptLine: keptLine
    readonly property alias problemLine: problemLine

    signal channelChosen(string channel)
    signal removeRequested
    signal moveRequested(int by)
    signal settingEdited(string name, var value)
    signal endingChosen(string ending)

    objectName: "pickRow"
    implicitHeight: box.implicitHeight
    Layout.fillWidth: true
    Layout.minimumWidth: 0
    Accessible.role: Accessible.Grouping
    Accessible.name: root.listed ? root.role.label : ""

    Keys.onDeletePressed: event => {
        if (root.listed && !root.locked)
            root.removeRequested()
        event.accepted = root.listed
    }
    Shortcut {
        sequence: "Alt+Up"
        autoRepeat: false
        enabled: root.listed && !root.locked && root.activeFocus && root.index > 0
        onActivated: root.moveRequested(-1)
    }
    Shortcut {
        sequence: "Alt+Down"
        autoRepeat: false
        enabled: root.listed && !root.locked && root.activeFocus && root.index < root.count - 1
        onActivated: root.moveRequested(1)
    }

    Rectangle {
        id: box
        anchors.fill: parent
        implicitHeight: column.implicitHeight + (root.listed ? Theme.space3 * 2 : 0)
        radius: Theme.radiusMedium
        color: root.listed ? Theme.surfaceSide : Theme.clear
        border.width: root.listed ? Theme.borderWidth : 0
        border.color: Theme.divider

        ColumnLayout {
            id: column
            x: root.listed ? Theme.space3 : 0
            y: root.listed ? Theme.space3 : 0
            width: parent.width - (root.listed ? Theme.space3 * 2 : 0)
            spacing: Theme.space2

            AppLabel {
                id: roleLabel
                objectName: "roleLabel"
                visible: !root.listed
                text: root.role.label
                role: "muted"
                Layout.fillWidth: true
                Layout.minimumWidth: 0
            }
            RowLayout {
                spacing: Theme.space2
                Layout.fillWidth: true

                AppComboBox {
                    id: channelBox
                    enabled: !root.locked
                    model: root.channelModel
                    currentValue: root.channel
                    accessibleName: root.role.label
                    field.objectName: "pickChannel"
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    onActivated: value => root.channelChosen(String(value))
                }
                AppIconButton {
                    id: removeButton
                    objectName: "pickRemove"
                    visible: root.listed
                    enabled: !root.locked
                    label: ExperimentWords.removePick()
                    iconName: "x"
                    onClicked: root.removeRequested()
                }
            }
            Flow {
                id: settings
                visible: root.pick !== null && (settingsRepeater.count > 0 || root.endings.length > 1)
                spacing: Theme.space3
                Layout.fillWidth: true
                Layout.preferredWidth: 0
                Layout.minimumWidth: 0

                Repeater {
                    id: settingsRepeater
                    model: root.pick ? root.role.settings : []

                    RunPickSetting {
                        id: setting

                        required property var modelData

                        spec: setting.modelData
                        visible: !root.hidden.includes(root.field + "." + setting.modelData.name)
                        held: root.pick ? root.pick.settings[setting.modelData.name] : undefined
                        problem: {
                            const found = root.problems[root.field + "." + setting.modelData.name]
                            return found !== undefined ? ExperimentWords.roleProblem(found, root.role) : ""
                        }
                        locked: root.locked
                        property string pickRole: root.role.name
                        property int pickIndex: root.index
                        property string settingName: setting.modelData.name
                        width: Math.min(settings.width, Math.max(implicitWidth, Theme.compactFieldWidth))
                        onValueEdited: (name, text) => root.settingEdited(name, text)
                        onSwitchEdited: (name, on) => root.settingEdited(name, on)
                    }
                }
                ColumnLayout {
                    id: endingBox
                    objectName: "pickEndingBox"
                    visible: root.endings.length > 1
                    spacing: Theme.space1

                    AppLabel {
                        text: ExperimentWords.atEnd()
                        role: "muted"
                    }
                    AppSegmented {
                        id: endingChoice
                        objectName: "pickEnding"
                        enabled: !root.locked
                        label: ExperimentWords.atEnd()
                        model: root.endings.map(code => ({ value: code, text: ExperimentWords.ending(code) }))
                        currentValue: root.pick ? (root.pick.atEnd ?? root.pick.endingDefault) : ""
                        onActivated: value => root.endingChosen(String(value))
                    }
                }
            }
            AppLabel {
                id: keptLine
                objectName: "pickKept"
                visible: root.kept !== null
                text: root.kept !== null ? ExperimentWords.keptAt(root.kept) : ""
                color: Theme.warning
                font.features: Theme.tabularDigits
                wrap: true
                Layout.fillWidth: true
                Layout.preferredWidth: 0
                Layout.minimumWidth: 0
            }
            AppLabel {
                id: problemLine
                objectName: "pickProblem"
                visible: root.problem !== undefined
                text: root.problem !== undefined ? ExperimentWords.roleProblem(root.problem, root.role) : ""
                role: "small"
                color: Theme.danger
                wrap: true
                Layout.fillWidth: true
                Layout.preferredWidth: 0
                Layout.minimumWidth: 0
            }
        }
    }
}
