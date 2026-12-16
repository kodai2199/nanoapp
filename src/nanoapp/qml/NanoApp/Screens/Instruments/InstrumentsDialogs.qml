pragma ComponentBehavior: Bound
import QtQuick
import NanoApp.Screens

// The sheets and dialogs of the instruments: add an instrument, the instrument's menu and questions, and
// limits, and the zero in progress. The screen opens them; what they did goes out as a signal. Fills the screen:
// the dialogs size by their parent.
Item {
    id: root

    readonly property alias addSheet: addSheet
    readonly property alias dialogs: dialogs
    readonly property alias zeroing: zeroing
    readonly property bool overlayOpen: addSheet.opened || dialogs.opened || zeroing.opened
    // An instrument was added (its name), or changed by its menu or questions ("" when it went).
    signal instrumentAdded(string name)
    signal instrumentChanged(string name)

    // What was open on the old instruments go.
    function closeAll() {
        addSheet.close()
        dialogs.closeAll()
    }

    // A refusal shown inside a sheet or a dialog is shown only there, never behind it as well: true when one of
    // them took it.
    function refuse(action, problem) {
        if (action === "addInstrument" && addSheet.opened) {
            addSheet.refuse(problem)
            return true
        }
        if (dialogs.refuse(action, Messages.said(problem)))
            return true
        return false
    }

    AddInstrumentSheet {
        id: addSheet
        onAdded: name => root.instrumentAdded(name)
    }

    InstrumentDialogs {
        id: dialogs
        onChanged: name => root.instrumentChanged(name)
    }

    ZeroingSheet {
        id: zeroing
    }
}
