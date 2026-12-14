pragma ComponentBehavior: Bound
import QtQuick
import NanoApp.Bridge
import NanoApp.Screens

// The sheets and dialogs of the bench: add an instrument, the instrument's menu and questions, work without
// limits, and the zero in progress. The screen opens them; what they did goes out as a signal. Fills the screen:
// the dialogs size by their parent.
Item {
    id: root

    readonly property alias addSheet: addSheet
    readonly property alias dialogs: dialogs
    readonly property alias warning: warning
    readonly property alias zeroing: zeroing
    readonly property bool overlayOpen: addSheet.opened || dialogs.opened || warning.opened || zeroing.opened
    // The role whose warning is open.
    property string warnRole
    readonly property var warnEntry: Bench.roles.find(entry => entry.name === warnRole)
    // True while `Bench.warn` is called and the core refused it: no dialog then.
    property bool warnRefused: false

    // An instrument was added (its name), or changed by its menu or questions ("" when it went).
    signal instrumentAdded(string name)
    signal instrumentChanged(string name)
    // The warning's "Set limits" was chosen for `role`.
    signal limitsRequested(string role)

    // The screen asks to work without limits on `role`: the dialog opens unless the core refuses.
    function warnFor(role) {
        root.warnRole = role
        warning.error = ""
        root.warnRefused = false
        Bench.warn(role) // the refusal comes back once (`refuse`): nothing is read
        if (!root.warnRefused)
            warning.open()
    }

    // What was open on the old bench goes.
    function closeAll() {
        addSheet.close()
        dialogs.closeAll()
        warning.close()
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
        if (action === "acceptNoLimits" && problem.code === "too-early") {
            warning.error = Messages.said(problem)
            // The dialog closes itself right after `confirmed`: open it again once that is done.
            Qt.callLater(warning.open)
            return true
        }
        if (action === "warn")
            root.warnRefused = true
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

    NoLimitsDialog {
        id: warning
        role: root.warnRole
        channel: root.warnEntry ? BenchWords.channelName(root.warnEntry.channel) : ""
        remaining: root.warnEntry ? root.warnEntry.warningRemaining : -1
        onSetLimits: role => root.limitsRequested(role)
    }

    ZeroingSheet {
        id: zeroing
    }
}
