pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls

// One pick of a role in the form: the channel it takes (a box of the channels the instruments offer, with "None" first
// for an optional role), its settings, and the problems and the kept value under it. A role of one channel is one
// line: its name, the box, the channel's limits read-only. How a pick ends is not asked here: it keeps its
// default (`atEndDefault`) unless its channel allows two ways (`atEndChoices`): then "At the end" asks. A list role's pick is a row of its own with a
// remove button, its limits under it. Alt+Up and Alt+Down move a pick of a list, Delete
// removes it. Reads what the form holds, says what the person did through signals; the card wires them to `Run`.
FocusScope {
    id: root

    // the role's declaration: `{name, label, kind, kindLabel, shape, min, max, settings, atEnds, offered}`
    required property var role
    // its place among the role's picks (0 for a role of one channel)
    required property int index
    // `{channel, settings, atEnd, atEndDefault}`, or null (an optional role left at None, a role with no channel)
    property var pick: null
    // the channels this pick may take: the offered ones no other pick has
    property var choices: []
    // the instruments' channels that fit the role, with what each is wired to and its limits (`[{channel, label, limits}]`)
    property var candidates: []
    // names of the fields the form hides (`Run.hidden`), problems by field (`Run.problems`)
    property var hidden: []
    property var problems: ({})
    // what the instruments say this pick's channel is kept at (`{value, unit}`), or null
    property var kept: null
    // the instruments' word on this channel's missing limits (`{accepted, remaining}`), or null
    property var noLimits: null
    property bool locked: false
    // the first pick of a list is not the last: where Alt+Up and Alt+Down may go
    property int count: 1

    readonly property string roleName: root.role.name
    readonly property bool listed: root.role.shape === "list"
    // what the SDK calls the pick: `sources[1]`, or `gate` for a role of one channel
    readonly property string field: root.listed ? root.role.name + "[" + root.index + "]" : root.role.name
    readonly property string channel: root.pick ? root.pick.channel : ""
    // the ways this pick's channel may end ("zero", "keep"); asked when there are two
    readonly property var atEndChoices: root.role.offered.find(item => item.channel === root.channel)?.atEnds ?? []
    readonly property var candidate: root.candidateOf(root.channel)
    readonly property bool onInstruments: root.pick === null || root.role.offered.some(item => item.channel === root.channel)
    readonly property var problem: {
        const found = root.problems[root.field]
        if (found !== undefined && !(root.listed && found.code === "not-on-instruments"))
            return found
        return root.onInstruments ? undefined : { code: "not-on-instruments" } // lint-ok: a code, not shown; the bridge said nothing for this pick, the row words it
    }
    readonly property var channelModel: {
        const items = root.role.shape === "optional" ? [{ value: "", text: ExperimentWords.noPick() }] : []
        for (const item of root.choices)
            items.push({ value: item.channel, text: ExperimentWords.channelText(item.channel, root.candidateOf(item.channel).label) })
        if (!root.onInstruments)
            items.push({ value: root.channel, text: ExperimentWords.channelText(root.channel, root.candidateOf(root.channel).label) })
        return items
    }
    readonly property alias channelBox: channelBox
    readonly property alias roleLabel: roleLabel
    readonly property alias removeButton: removeButton
    readonly property alias atEndChoice: atEndChoice
    readonly property alias settingViews: settingsRepeater
    readonly property alias keptLine: keptLine
    readonly property Item limitsLine: root.listed ? limitsBelow : limitsInline
    readonly property alias noLimitsLine: noLimitsLine
    readonly property alias noLimitsButton: noLimitsButton
    readonly property alias problemLine: problemLine

    function candidateOf(channel) {
        return root.candidates.find(item => item.channel === channel) ?? ({ channel: channel, label: "", limits: ({}) })
    }

    signal channelChosen(string channel)
    signal removeRequested
    signal noLimitsRequested
    signal moveRequested(int by)
    signal settingEdited(string name, var value)
    signal atEndEdited(string value)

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

        RowLayout {
            spacing: Theme.space3
            Layout.fillWidth: true
            Layout.minimumWidth: 0

            AppLabel {
                id: roleLabel
                objectName: "roleLabel"
                visible: !root.listed
                text: root.role.label
                role: "strong"
                elide: Text.ElideRight
                Layout.preferredWidth: Theme.space7 * 2
                Layout.minimumWidth: 0
            }
            AppComboBox {
                id: channelBox
                enabled: !root.locked
                model: root.channelModel
                currentValue: root.channel
                accessibleName: root.role.label
                field.objectName: "pickChannel"
                Layout.fillWidth: root.listed
                Layout.preferredWidth: root.listed ? -1 : Theme.space7 * 6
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
            // the channel's limits, read-only, on the role's own line
            AppLabel {
                id: limitsInline
                objectName: "pickLimits"
                visible: !root.listed && text !== ""
                text: root.pick !== null ? ExperimentWords.limitsShort(root.candidate.limits) : ""
                role: "muted"
                elide: Text.ElideRight
                Layout.fillWidth: true
                Layout.minimumWidth: 0
            }
        }
        Flow {
            id: settings
            visible: root.pick !== null && settingsRepeater.count > 0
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
                        return found !== undefined ? Messages.said(found) : ""
                    }
                    locked: root.locked
                    property string settingName: setting.modelData.name
                    width: Math.min(settings.width, Math.max(implicitWidth, Theme.compactFieldWidth))
                    onEdited: (name, value) => root.settingEdited(name, value)
                }
            }
        }
        RowLayout {
            visible: root.pick !== null && root.atEndChoices.length > 1
            spacing: Theme.space3
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            AppLabel {
                text: ExperimentWords.atEnd()
                role: "muted"
            }
            AppSegmented {
                id: atEndChoice
                objectName: "atEndChoice"
                enabled: !root.locked
                label: ExperimentWords.atEnd()
                model: root.atEndChoices.map(code => ({ value: code, text: ExperimentWords.atEndValue(code) }))
                currentValue: root.pick?.atEnd ?? root.pick?.atEndDefault ?? ""
                onActivated: value => root.atEndEdited(String(value))
            }
        }
        AppLabel {
            id: limitsBelow
            objectName: "pickLimits"
            visible: root.listed && text !== ""
            text: root.pick !== null ? ExperimentWords.limitsShort(root.candidate.limits) : ""
            role: "muted"
            wrap: true
            Layout.fillWidth: true
            Layout.preferredWidth: 0
            Layout.minimumWidth: 0
        }
            RowLayout {
                id: noLimitsLine
                objectName: "pickNoLimits"
                visible: root.pick !== null && root.noLimits !== null
                spacing: Theme.space3
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                AppLabel {
                    text: root.noLimits !== null && root.noLimits.accepted ? qsTr("Working without limits.") : qsTr("No limits are set for this channel, so a run is refused.")
                    role: "small"
                    color: Theme.warning
                    wrap: true
                    Layout.fillWidth: true
                    Layout.preferredWidth: 0
                    Layout.minimumWidth: 0
                }
                AppButton {
                    id: noLimitsButton
                    objectName: "noLimitsButton"
                    visible: root.noLimits !== null && !root.noLimits.accepted
                    enabled: !root.locked
                    text: qsTr("Work without limits…")
                    variant: "quiet"
                    small: true
                    onClicked: root.noLimitsRequested()
                }
            }
            AppLabel {
                id: keptLine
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
                visible: root.problem !== undefined
                text: root.problem === undefined ? "" : root.problem.words !== undefined ? Messages.said(root.problem) : ExperimentWords.notOnInstruments(root.channel)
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
