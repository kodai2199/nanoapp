import QtQuick

// "Copy": puts `value` on the clipboard.
AppButton {
    id: root
    property string value

    function copy() {
        Clipboard.copy(root.value)
    }

    text: qsTr("Copy")
    onClicked: root.copy()
}
