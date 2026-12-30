pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Controls
import NanoApp.Bridge
import NanoApp.Screens

// The Connections card of the open experiment, on its page and in the "Next run" sheet: a row for each role, then
// Confirm connections, which alone saves what is shown as the project's choice. Whether it is confirmed is the
// bridge's word (`Run.confirmed`).
ExperimentSection {
    id: root
    required property var experiment
    property bool locked: false
    // a run goes: the card says its channels, as it was started, and nothing of the next run
    property bool going: false
    readonly property var picks: root.going ? Run.runForm.picks : Run.picks

    readonly property alias wires: wires
    readonly property alias confirmButton: confirmButton
    readonly property alias noLimitsDialog: noLimitsDialog
    // a run whose experiment left the offers brings its own roles
    readonly property var roles: (root.going ? Run.runForm.roles : null) ?? root.experiment.roles ?? []
    readonly property var wiring: root.going ? Run.runForm.wiring : ExperimentConnections.roles
    signal connectionsConfirmed

    // the choices are kept for the project (also the ones the instruments only suggested), then the card folds
    function confirm() {
        Run.confirmConnections()
        if (Run.confirmed)
            root.connectionsConfirmed()
    }

    title: qsTr("Connections")
    // the picked channels without limits not yet accepted: "Work without limits…" is in their row
    wanting: root.going ? [] : root.roles.filter(role => !Run.hidden.includes(role.name))
        .reduce((found, role) => found.concat(Array.from(root.picks[role.name] ?? []).map(pick => pick.channel)), [])
        .filter(channel => Instruments.noLimits[channel]?.accepted === false)
    // "gate → smu1 a (back gate) · drain → smu1 b (drain)": what plays each role
    summary: ExperimentWords.wiresSummary(root.roles.map(role => {
        return { role: role.label, channels: (root.picks[role.name] ?? []).map(pick => ({ channel: pick.channel, label: InstrumentsWords.wiredLabel(pick.channel) })) }
    }))
    ready: root.going || Run.confirmed
    held: root.going || Run.confirmed ? "" : qsTr("Not confirmed")
    // the Edit button folds away: focus goes to Confirm, where the card is open again
    onEditRequested: {
        Run.editConnections()
        Qt.callLater(() => confirmButton.forceActiveFocus(Qt.TabFocusReason))
    }

    AppLabel {
        objectName: "connectionsNote"
        visible: !root.going
        text: qsTr("Choose the channel that plays each role. Confirm to keep it for next time.")
        role: "muted"
        wrap: true
        Layout.fillWidth: true
        Layout.preferredWidth: 0
    }
    ExperimentWires {
        id: wires
        roles: root.roles
        picks: root.picks
        hidden: root.going ? Run.runForm.hidden : Run.hidden
        problems: root.going ? ({}) : Run.problems
        wiring: root.wiring
        noLimits: Instruments.noLimits
        instrumentsRoles: Instruments.kept.map(item => ({ channel: item.instrument + ":" + item.channel, kept: { value: item.value, unit: item.unit } }))
        locked: root.locked
        onAddRequested: role => Run.addPick(role, "")
        onRemoveRequested: (role, index) => Run.removePick(role, index)
        onMoveRequested: (role, from, to) => Run.movePick(role, from, to)
        onChannelChosen: (role, index, channel) => Run.setPickChannel(role, index, channel)
        onNoLimitsRequested: channel => noLimitsDialog.ask(channel)
        onSettingEdited: (role, index, name, value) => Run.setPickSetting(role, index, name, value)
        onAtEndEdited: (role, index, value) => Run.setPickAtEnd(role, index, value)
    }
    AppButton {
        id: confirmButton
        objectName: "confirmConnectionsButton"
        visible: !root.going
        text: qsTr("Confirm connections")
        variant: "accent"
        enabled: Run.confirmable && !root.locked
        onClicked: root.confirm()
    }
    ExperimentNoLimits {
        id: noLimitsDialog
    }
}
