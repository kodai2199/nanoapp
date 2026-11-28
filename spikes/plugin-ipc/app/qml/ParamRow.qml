import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// One manifest parameter: name, numeric field pre-filled with the default, unit.
RowLayout {
    id: row

    required property var param
    required property bool locked
    readonly property alias field: field
    signal edited

    Label {
        text: row.param.name
        Layout.preferredWidth: 70
        elide: Text.ElideRight
    }
    TextField {
        id: field

        Layout.fillWidth: true
        text: String(row.param.default)
        selectByMouse: true
        enabled: !row.locked
        inputMethodHints: Qt.ImhFormattedNumbersOnly
        validator: DoubleValidator {
            locale: "C"
            notation: DoubleValidator.StandardNotation
            bottom: row.param.min !== undefined ? row.param.min : -Infinity
            top: row.param.max !== undefined ? row.param.max : Infinity
        }
        onAcceptableInputChanged: row.edited()
    }
    Label {
        text: row.param.unit || ""
        Layout.preferredWidth: 30
        opacity: 0.7
    }
}
