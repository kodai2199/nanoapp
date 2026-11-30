pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls

// The instruments of a run, a block per role, side by side while the width allows: the role, the instrument and
// channel it used, the limits it was held to (one line of the Bench's words) and its readings. "Simulated" is said
// once, in the card's corner; a role tags itself only for what differs (simulated among real ones, no limits
// accepted). `roles`: a list of `{role, instrument, channel, limits, readings, simulated, noLimits, problem}`.
Rectangle {
    id: root
    objectName: "runInstrumentsCard"

    property string title: qsTr("Instruments")
    property var roles: []
    // A run goes: the card says so quietly, in its corner.
    property bool inRun: false
    // Any role simulated: one tag in the card's corner.
    readonly property bool anySimulated: roles.some(entry => entry.simulated)
    // Some roles simulated and some not: those say so themselves.
    readonly property bool mixed: anySimulated && !roles.every(entry => entry.simulated)
    // The narrowest a role's block gets before the blocks go one under the other.
    readonly property real roleMinWidth: Theme.cardMinWidth - Theme.space4 * 2

    // A role with `problem` (a sentence: "no channel chosen") has nothing behind it: "Go to the bench".
    signal goToBench

    implicitHeight: column.implicitHeight + Theme.space4 * 2
    implicitWidth: Theme.cardMinWidth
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
        spacing: Theme.space3

        RowLayout {
            spacing: Theme.space2
            Layout.fillWidth: true

            AppLabel {
                text: root.title
                role: "name"
                Layout.fillWidth: true
                Layout.minimumWidth: 0
            }
            AppLabel {
                objectName: "instrumentsInRun"
                visible: root.inRun
                text: qsTr("in a run")
                role: "muted"
            }
            AppTag {
                objectName: "instrumentsSimulated"
                visible: root.anySimulated
                text: qsTr("Simulated")
                tone: "neutral"
            }
        }
        AppLabel {
            objectName: "noInstruments"
            visible: root.roles.length === 0
            text: qsTr("No instrument was used")
            role: "muted"
            Layout.fillWidth: true
        }
        GridLayout {
            id: grid
            visible: root.roles.length > 0
            columns: Math.max(1, Math.min(root.roles.length,
                Math.floor((width + columnSpacing) / (root.roleMinWidth + columnSpacing))))
            columnSpacing: Theme.space4
            rowSpacing: Theme.space3
            Layout.fillWidth: true
            Layout.minimumWidth: 0

            Repeater {
                model: root.roles

                ColumnLayout {
                    id: item

                    required property var modelData

                    objectName: "runRole"
                    spacing: Theme.space1
                    Layout.fillWidth: true
                    Layout.preferredWidth: root.roleMinWidth
                    Layout.minimumWidth: 0
                    Layout.alignment: Qt.AlignTop

                    RowLayout {
                        spacing: Theme.space2
                        Layout.fillWidth: true

                        AppLabel {
                            objectName: "roleName"
                            text: item.modelData.role
                            role: "strong"
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                        }
                        AppLabel {
                            objectName: "roleChannel"
                            visible: (item.modelData.instrument ?? "") !== ""
                            text: item.modelData.channel !== ""
                                ? qsTr("%1 · channel %2").arg(item.modelData.instrument).arg(item.modelData.channel)
                                : item.modelData.instrument
                            role: "muted"
                            elide: Text.ElideLeft
                            Layout.maximumWidth: root.roleMinWidth * 2 / 3
                        }
                    }
                    AppLabel {
                        objectName: "roleLimits"
                        visible: item.modelData.limits !== ""
                        text: item.modelData.limits
                        role: "detail"
                        wrap: true
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                    }
                    AppLabel {
                        objectName: "roleReadings"
                        visible: (item.modelData.readings ?? "") !== ""
                        text: item.modelData.readings ?? ""
                        role: "detail"
                        font.features: Theme.tabularDigits
                        elide: Text.ElideRight
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                    }
                    RowLayout {
                        visible: (item.modelData.problem ?? "") !== ""
                        spacing: Theme.space2
                        Layout.fillWidth: true

                        AppLabel {
                            objectName: "roleProblem"
                            text: item.modelData.problem ?? ""
                            color: Theme.warning
                            wrap: true
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                        }
                        AppButton {
                            objectName: "roleBench"
                            text: qsTr("Go to the bench")
                            small: true
                            variant: "quiet"
                            onClicked: root.goToBench()
                        }
                    }
                    Flow {
                        spacing: Theme.space2
                        Layout.fillWidth: true

                        AppTag {
                            objectName: "roleSimulated"
                            visible: item.modelData.simulated && root.mixed
                            text: qsTr("Simulated")
                            tone: "neutral"
                        }
                        AppTag {
                            objectName: "roleNoLimits"
                            visible: item.modelData.noLimits
                            text: qsTr("No limits, accepted")
                            tone: "warning"
                        }
                    }
                }
            }
        }
    }
}
