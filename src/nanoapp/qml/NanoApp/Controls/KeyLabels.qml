pragma Singleton
import QtQuick

// The label of each key, in one place: the menus, the status line and the cards show the same
// caps in every language. Arrows and Enter are glyphs and stay as they are.
QtObject {
    // The system the labels are for; a test sets it to pretend another one. The app's Ctrl is the
    // Command key on macOS (Qt swaps the two there), so the caps say so.
    property string system: Qt.platform.os
    readonly property string ctrl: system === "osx" || system === "macos" ? "⌘" : qsTr("Ctrl")
    readonly property string enter: "↵"
    readonly property string l: qsTr("L")
    readonly property string shiftL: "Shift L"  // lint-ok: a key cap, not words
    readonly property string esc: qsTr("Esc")
    readonly property string del: qsTr("Del")
    readonly property string f2: "F2" // lint-ok: a key cap, not words
    readonly property string f3: "F3" // lint-ok: a key cap, not words
    readonly property string alt: qsTr("Alt")
    readonly property string ctrlF: ctrl + " F"  // lint-ok: a key cap, not words
    readonly property string ctrlI: ctrl + " I"  // lint-ok: a key cap, not words
    readonly property string ctrlE: ctrl + " E"  // lint-ok: a key cap, not words
    readonly property string shiftA: "Shift A"  // lint-ok: a key cap, not words
    readonly property string h: "H"  // lint-ok: a key cap, not words
    readonly property string ctrlH: ctrl + " H"  // lint-ok: a key cap, not words
    readonly property string ctrlEnter: ctrl + " ↵"
    readonly property string ctrlShiftEnter: ctrl + " Shift ↵"  // lint-ok: a key cap, not words
    readonly property string space: qsTr("Space")
    readonly property string ctrlPeriod: ctrl + " ."
    readonly property string tab: qsTr("Tab")
    readonly property string ctrlN: ctrl + " N"  // lint-ok: a key cap, not words
    readonly property string ctrlU: ctrl + " U"  // lint-ok: a key cap, not words
    readonly property string ctrl1: ctrl + " 1"
    readonly property string ctrl2: ctrl + " 2"
    readonly property string ctrl3: ctrl + " 3"
    readonly property string ctrlComma: ctrl + " ,"
    readonly property var arrows: ["←", "→", "↑", "↓"]
    readonly property var vertical: ["↑", "↓"]
}
