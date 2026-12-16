import QtQuick
import NanoApp.Controls
import NanoApp.Bridge

// What can be done to one instrument: its menu, Rename, Change address and Remove (which asks first). The
// screen calls `openMenu` and `askRemove`; every change goes through the Instruments bridge.
Item {
    id: root
    readonly property alias menu: menu
    readonly property alias rename: rename
    readonly property alias address: address
    readonly property alias remove: remove

    property var target: ({})
    readonly property bool opened: menu.opened || rename.opened || address.opened || remove.opened
    // The name an action was asked for, to put the focus back on its card.
    signal changed(string name)

    function openMenu(row, anchor, where) {
        root.target = row
        const connected = row.status === "ok" || row.status === "busy"
        const why = InstrumentsWords.instrumentWhy(row)
        menu.items = [
            { id: connected ? "disconnect" : "connect", text: connected ? qsTr("Disconnect") : qsTr("Connect") },  // lint-ok: disconnect and connect are menu entry ids, not shown
            { id: "rename", text: qsTr("Rename…") },  // lint-ok: rename is a menu entry id, not shown
            { id: "address", text: qsTr("Change address…") },  // lint-ok: address is a menu entry id, not shown
            { separator: true },
            { id: "remove", text: qsTr("Remove from this PC"), keys: [KeyLabels.del], danger: true, iconName: "trash-2" },  // lint-ok: remove is a menu entry id, not shown
            { note: true, text: qsTr("No data is deleted: runs and files stay where they are.") },
            // the whole of the state, which the card shows short
            ...(why !== "" ? [{ separator: true }, { note: true, text: why }] : [])
        ]
        menu.openAt(anchor, where)
    }

    // The instruments are reopened: whatever is open on the old one goes.
    function closeAll() {
        menu.close()
        rename.close()
        address.close()
        remove.close()
    }

    function askRemove(row) {
        root.target = row
        remove.open()
    }

    // A refusal of Rename or Change address, shown under the field.
    function refuse(action, sentence) {
        if (action === "renameInstrument" && rename.opened)
            rename.error = sentence
        else if (action === "setAddress" && address.opened)
            address.error = sentence
        else
            return false
        return true
    }

    function run(id) {
        if (id === "connect")
            Instruments.connectInstrument(root.target.name)
        else if (id === "disconnect")
            Instruments.disconnectInstrument(root.target.name)
        else if (id === "rename")
            rename.open()
        else if (id === "address")
            address.open()
        else if (id === "remove")
            remove.open()
        root.changed(root.target.name)
    }

    AppMenu {
        id: menu
        objectName: "instrumentMenu"
        onTriggered: itemId => root.run(itemId)
    }

    InstrumentFieldDialog {
        id: rename
        objectName: "renameDialog"
        title: qsTr("Rename %1").arg(root.target.name ?? "")
        label: qsTr("New name")
        value: root.target.name ?? ""
        submitText: qsTr("Rename")
        onSubmitted: {
            const name = rename.text.trim()
            Instruments.renameInstrument(root.target.name, name)
            if (rename.error === "") {
                rename.close()
                root.changed(name)
            }
        }
    }

    InstrumentFieldDialog {
        id: address
        objectName: "addressDialog"
        title: qsTr("Change the address of %1").arg(root.target.name ?? "")
        label: qsTr("New address")
        value: root.target.address ?? ""
        submitText: qsTr("Change")
        onSubmitted: {
            Instruments.setAddress(root.target.name, address.text.trim())
            if (address.error === "") {
                address.close()
                root.changed(root.target.name)
            }
        }
    }

    AppConfirmDialog {
        id: remove
        objectName: "removeInstrumentDialog"
        title: qsTr("Remove %1 from this PC?").arg(root.target.name ?? "")
        message: qsTr("Projects that use %1 will ask for a channel again. No data is deleted.").arg(root.target.name ?? "")
        confirmText: qsTr("Remove from this PC")
        cancelText: qsTr("Cancel")
        danger: true
        onConfirmed: {
            Instruments.removeInstrument(root.target.name)
            root.changed("")
        }
    }
}
