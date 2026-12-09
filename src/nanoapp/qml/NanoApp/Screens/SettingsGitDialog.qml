import QtQuick
import QtQuick.Layouts
import NanoApp.Controls

// Asks for a Git address and, if wanted, a tag or branch; says an empty address under its field.
AppFormDialog {
    id: root

    readonly property alias addressField: address

    // The address (and the tag or branch) was typed.
    signal added(string url, string ref)

    onSubmitted: {
        if (address.text.trim() === "")
            root.error = qsTr("Type an address first.")
        else
            root.added(address.text.trim(), ref.text.trim())
    }

    objectName: "gitDialog"
    title: qsTr("Add a plugin from Git")
    cancelText: qsTr("Cancel")
    cancelName: "gitCancel"
    submitText: qsTr("Add")
    submitName: "gitAdd"
    initialFocus: address.field
    onAboutToShow: {
        address.text = ""
        ref.text = ""
        root.error = ""
    }

    AppLabel {
        text: qsTr("NanoApp copies the repository into your plugins folder. Leave the tag or branch empty for the newest tag.")
        role: "detail"
        wrap: true
        Layout.fillWidth: true
    }

    AppTextField {
        id: address
        objectName: "gitAddress"
        field.objectName: "gitAddressInput"
        label: qsTr("Address")
        placeholderText: "https://github.com/lab/plugin" // lint-ok: an example address, not words
        errorText: root.error
        Layout.fillWidth: true
        onTextChanged: root.error = ""
    }

    AppTextField {
        id: ref
        objectName: "gitRef"
        field.objectName: "gitRefInput"
        label: qsTr("Tag or branch (optional)")
        Layout.fillWidth: true
    }
}
