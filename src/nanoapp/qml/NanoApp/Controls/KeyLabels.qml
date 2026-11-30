pragma Singleton
import QtQuick

// The label of each key, in one place: the menus, the status line and the cards show the same
// caps in every language. Arrows, Enter and the slash are glyphs and stay as they are.
QtObject {
    readonly property string enter: "↵"
    readonly property string slash: "/"
    readonly property string l: qsTr("L")
    readonly property string esc: qsTr("Esc")
    readonly property string del: qsTr("Del")
    readonly property string alt: qsTr("Alt")
    readonly property string ctrlK: qsTr("Ctrl K")
    readonly property string ctrlI: qsTr("Ctrl I")
    readonly property string ctrlE: qsTr("Ctrl E")
    readonly property string ctrlEnter: qsTr("Ctrl ↵")
    readonly property string ctrlShiftEnter: qsTr("Ctrl Shift ↵")
    readonly property string space: qsTr("Space")
    readonly property string ctrlPeriod: qsTr("Ctrl .")
    readonly property string tab: qsTr("Tab")
    readonly property string ctrlN: qsTr("Ctrl N")
    readonly property string ctrlU: qsTr("Ctrl U")
    readonly property string ctrlComma: qsTr("Ctrl ,")
    readonly property var arrows: ["←", "→", "↑", "↓"]
    readonly property var vertical: ["↑", "↓"]
}
