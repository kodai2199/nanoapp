import QtQuick
import NanoApp.Theme

// "Copy": puts `value` on the clipboard.
AppButton {
    id: root
    property string value

    function copy() {
        clipboard.text = root.value
        clipboard.selectAll()
        clipboard.copy()
    }

    text: qsTr("Copy")
    onClicked: root.copy()

    TextEdit {
        id: clipboard
        visible: false
        font.family: Theme.fontFamily
    }
}
