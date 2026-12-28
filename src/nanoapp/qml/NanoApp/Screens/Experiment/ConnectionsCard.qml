pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Controls
import NanoApp.Bridge
import NanoApp.Screens

// The Connections card of the open experiment, on its page and in the "Next run" sheet: a row for each role, then
// Confirm connections, which saves what is shown as the project's choice. Whether it is confirmed is the bridge's
// word (`Run.confirmed`); every change of channel here is an Edit until Confirm.
ExperimentSection {
    id: root
    required property var experiment
    property bool locked: false

    readonly property alias wires: wires
    readonly property alias confirmButton: confirmButton
    readonly property alias noLimitsDialog: noLimitsDialog
    readonly property var roles: root.experiment.roles ?? []
    readonly property var wiring: ExperimentConnections.roles
    // every role has the channels it needs
    readonly property bool picksComplete: root.roles.every(role => (Run.picks[role.name] ?? []).length >= RoleChoices.needed(role))
    // the card folds only with nothing left to see in it
    readonly property bool settled: Run.confirmed && RoleChoices.lost(root.roles) === undefined

    signal connectionsConfirmed

    function unconfirm() {
        Run.editConnections()
    }
    // the choices are kept for the project (also the ones the instruments only suggested), then the card folds
    function confirm() {
        Run.confirmConnections()
        if (Run.confirmed)
            root.connectionsConfirmed()
    }
    // a list role's channels, in run order, go to the project's connections
    function saveList(role) {
        if (root.roles.find(item => item.name === role)?.shape === "list")
            ExperimentConnections.choose(role, (Run.picks[role] ?? []).map(pick => pick.channel).join(", "))
    }

    title: qsTr("Connections")
    // "gate → smu1 a (back gate) · drain → smu1 b (drain)": what plays each role
    summary: ExperimentWords.wiresSummary(root.roles.map(role => {
        const candidates = root.wiring.find(item => item.name === role.name)?.candidates ?? []
        return { role: role.label, channels: (Run.picks[role.name] ?? []).map(pick => ({ channel: pick.channel, label: candidates.find(item => item.channel === pick.channel)?.label })) }
    }))
    ready: root.picksComplete && Run.confirmed
    held: Run.confirmed ? "" : qsTr("Not confirmed")
    // the Edit button folds away: focus goes to Confirm, where the card is open again
    onEditRequested: {
        root.unconfirm()
        Qt.callLater(() => confirmButton.forceActiveFocus(Qt.TabFocusReason))
    }

    AppLabel {
        objectName: "connectionsNote"
        text: qsTr("Choose the channel that plays each role. Your choice is kept for next time.")
        role: "muted"
        wrap: true
        Layout.fillWidth: true
        Layout.preferredWidth: 0
    }
    ExperimentWires {
        id: wires
        roles: root.roles
        picks: Run.picks
        hidden: Run.hidden
        problems: Run.problems
        wiring: root.wiring
        noLimits: Instruments.noLimits
        instrumentsRoles: Instruments.kept.map(item => ({ channel: item.instrument + ":" + item.channel, kept: { value: item.value, unit: item.unit } }))
        locked: root.locked
        onAddRequested: (role, channel) => {
            root.unconfirm()
            Run.addPick(role, channel)
            root.saveList(role)
        }
        onRemoveRequested: (role, index) => {
            root.unconfirm()
            Run.removePick(role, index)
            root.saveList(role)
        }
        onMoveRequested: (role, from, to) => {
            root.unconfirm()
            Run.movePick(role, from, to)
            root.saveList(role)
        }
        onChannelChosen: (role, index, channel) => {
            root.unconfirm()
            if (root.roles.find(item => item.name === role)?.shape !== "list")
                ExperimentConnections.choose(role, channel)
            Run.setPickChannel(role, index, channel)
            root.saveList(role)
        }
        onNoLimitsRequested: channel => noLimitsDialog.ask(channel)
        onSettingEdited: (role, index, name, value) => Run.setPickSetting(role, index, name, value)
        onAtEndEdited: (role, index, value) => Run.setPickAtEnd(role, index, value)
    }
    AppButton {
        id: confirmButton
        objectName: "confirmConnectionsButton"
        text: qsTr("Confirm connections")
        variant: "accent"
        enabled: root.picksComplete && root.roles.every(role => RoleChoices.present(role)) && !root.locked
        onClicked: root.confirm()
    }
    ExperimentNoLimits {
        id: noLimitsDialog
    }
}
