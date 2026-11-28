import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Bridge

// What every screen is built on: a title, one column of comfortable width in the middle (what is
// declared inside goes into it) and the hooks the window uses.
FocusScope {
    id: root

    property string title
    // The item that gets the focus when the screen appears; the screen itself when none.
    property Item mainItem
    // True while one of the screen's dialogs is open: Esc and the keys of the window are theirs.
    property bool dialogOpen: false
    default property alias content: column.data
    readonly property int columnWidth: Math.min(width - Theme.space5 * 2, Theme.space7 * 13)

    // The screen is done and the window should go on to the next one.
    signal advance
    // The window is about to go back from this screen.
    signal leaving
    // The data this screen shows may be out of date: read it again (the window shows the screen, or
    // is active again).
    signal refresh
    // The screen asks the window to show the settings.
    signal openSettings

    function focusMain() {
        (mainItem ? mainItem : root).forceActiveFocus(Qt.TabFocusReason)
    }

    // Typing a letter on a list goes to the search field. True when the key was taken.
    function typeInto(search, event) {
        const text = event.text
        if (event.modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier))
            return false
        if (text.length === 0 || text.trim() === "" || text.charCodeAt(0) < 32
                || text.charCodeAt(0) === 127)
            return false
        search.text = search.text + text
        search.field.forceActiveFocus()
        search.field.cursorPosition = search.text.length
        return true
    }

    // A run count with the date of the last run, or that there are none yet.
    function runsText(runs, last) {
        if (runs === 0)
            return qsTr("No runs yet")
        // The month is written out, in the app's language, so that no one reads 3/5 as March.
        return qsTr("%n run(s), the last on %1", "", runs)
            .arg(new Date(last).toLocaleDateString(Qt.locale(Language.language), "d MMM yyyy"))
    }

    ColumnLayout {
        id: column
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.topMargin: Theme.space5
        anchors.bottomMargin: Theme.space5
        width: root.columnWidth
        spacing: Theme.space4
    }
}
