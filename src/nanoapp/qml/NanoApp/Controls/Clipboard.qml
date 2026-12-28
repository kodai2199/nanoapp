pragma Singleton
import QtQuick
import NanoApp.Theme

// Puts a text on the clipboard.
QtObject {
    id: root
    readonly property TextEdit edit: TextEdit {
        visible: false
        font.family: Theme.fontFamily
    }

    function copy(text: string): void {
        root.edit.text = text
        root.edit.selectAll()
        root.edit.copy()
    }
}
