import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// One row of a settings sheet: title and note at the left, the control (declare it inside) at the right.
RowLayout {
    id: root

    property string title
    property string note
    default property alias control: slot.data

    spacing: Theme.space4
    Layout.fillWidth: true
    Accessible.role: Accessible.Grouping
    Accessible.name: title
    Accessible.description: note

    ColumnLayout {
        spacing: Theme.space1
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Layout.alignment: Qt.AlignVCenter

        AppLabel {
            text: root.title
            role: "name"
            wrap: true
            Layout.fillWidth: true
        }
        AppLabel {
            visible: root.note !== ""
            text: root.note
            role: "detail"
            wrap: true
            Layout.fillWidth: true
            // A long note wraps in what the title's column gets; it never pushes the control out of the row.
            Layout.preferredWidth: 0
        }
    }
    RowLayout {
        id: slot

        spacing: Theme.space2
        Layout.fillWidth: true
        Layout.maximumWidth: Math.ceil(implicitWidth)
        Layout.alignment: Qt.AlignVCenter
        Layout.minimumWidth: 0
    }
}
