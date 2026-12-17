pragma ComponentBehavior: Bound
import QtQuick
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge
import NanoApp.Screens

// The menus and dialogs of the experiment's page: export, "Before this run" and the series. The page opens
// them; the series asked goes out as a signal. Fills the page, as the dialogs size themselves by it.
Item {
    id: root
    required property var parameters
    readonly property alias exportMenu: exportMenu
    readonly property alias seriesDialog: seriesDialog
    readonly property alias beforeRunDialog: beforeRunDialog
    readonly property bool overlayOpen: exportMenu.opened || seriesDialog.opened || beforeRunDialog.opened
    signal seriesAdded(string parameter, string text, bool waitBetween, var settle)
    signal seriesRepeated(var ids, string parameter, string text, bool waitBetween, var settle)

    // The series dialog: for the waiting runs `ids`, or (empty) for the open experiment's form.
    function askSeries(ids) {
        seriesDialog.ids = ids
        seriesDialog.open()
    }

    function copyText(text) {
        clipboard.text = text
        clipboard.selectAll()
        clipboard.copy()
    }

    TextEdit {
        id: clipboard
        visible: false
        font.family: Theme.fontFamily
    }
    AppMenu {
        id: exportMenu
        objectName: "pageExportMenu"
        items: [
            { id: "csv", text: qsTr("Export as CSV"), iconName: "external-link" },  // lint-ok: the id csv of a menu entry, not shown
            { id: "feather", text: qsTr("Export as Feather"), iconName: "external-link" },  // lint-ok: the id feather of a menu entry, not shown
            { id: "png", text: qsTr("Export as PNG"), iconName: "external-link" }  // lint-ok: the id png of a menu entry, not shown
        ]
        onTriggered: itemId => Run.export(itemId)
    }

    BeforeRunDialog {
        id: beforeRunDialog
    }

    SeriesDialog {
        id: seriesDialog
        parameters: root.parameters
        onAdded: (parameter, text, waitBetween, settle) => root.seriesAdded(parameter, text, waitBetween, settle)
        onRepeated: (ids, parameter, text, waitBetween, settle) => root.seriesRepeated(ids, parameter, text, waitBetween, settle)
    }
}
