pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// What each installed driver found in the last search: its instruments, nothing, why it was not
// searched, or why it could not search. Opened from the Add instrument sheet.
AppDialog {
    id: root

    readonly property Item rows: driverList
    readonly property alias closeButton: closeButton

    objectName: "searchDetailsDialog"
    title: qsTr("What each driver found")
    initialFocus: closeButton

    Repeater {
        id: driverList

        model: Instruments.searched

        ColumnLayout {
            id: row

            required property var modelData
            readonly property alias nameLabel: nameLabel
            readonly property alias outcome: outcome
            readonly property bool failed: InstrumentsWords.searchKind(modelData) === "failed"

            spacing: 0
            Layout.fillWidth: true

            AppLabel {
                id: nameLabel

                text: row.modelData.driverName
                font.weight: Theme.weightMedium
                wrap: true
                Layout.fillWidth: true
            }

            AppLabel {
                id: outcome

                text: InstrumentsWords.searchResult(row.modelData, Instruments.found.filter(entry => entry.driver === row.modelData.driver))
                role: "detail"
                color: row.failed ? Theme.danger : Theme.textMuted
                wrap: true
                Layout.fillWidth: true
            }
        }
    }

    buttons: [
        AppButton {
            id: closeButton

            objectName: "searchDetailsClose"
            text: qsTr("Close")
            onClicked: root.close()
        }
    ]
}
