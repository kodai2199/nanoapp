import QtQuick
import NanoApp.Theme

// A text field with the search icon and a button that clears it; Esc clears it too.
AppTextField {
    id: root

    // The accessible name and tooltip of the clear button.
    required property string clearLabel

    iconName: "search"
    // Keys that reach the field, shown as key caps while it is empty.
    property var keys: []
    Keys.onEscapePressed: event => {
        if (text === "") {
            event.accepted = false
            return
        }
        clear()
    }

    function clear() {
        field.clear()
        field.forceActiveFocus()
    }

    trailing: [
        AppKeys {
            visible: root.text === "" && root.keys.length > 0
            keys: root.keys
            anchors.verticalCenter: parent.verticalCenter
        },
        AppIconButton {
            visible: root.text !== ""
            label: root.clearLabel
            iconName: "x"
            focusPolicy: Qt.NoFocus
            implicitHeight: Theme.controlHeightSmall
            onClicked: root.clear()
        }
    ]
}
