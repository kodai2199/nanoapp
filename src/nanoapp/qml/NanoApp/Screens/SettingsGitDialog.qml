import QtQuick
import QtQuick.Layouts
import NanoApp.Controls

// Asks for a Git address and, if wanted, a tag or branch; says an empty address under its field.
AppDialog {
    id: root

    property string error
    readonly property alias addressField: address

    signal submitted(string url, string ref)

    function submit(): void {
        if (address.text.trim() === "") {
            root.error = qsTr("Type an address first.")
            return
        }
        root.submitted(address.text.trim(), ref.text.trim())
    }

    objectName: "gitDialog"
    title: qsTr("Add a plugin from Git")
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
        onAccepted: root.submit()
        onTextChanged: root.error = ""
    }

    AppTextField {
        id: ref
        objectName: "gitRef"
        field.objectName: "gitRefInput"
        label: qsTr("Tag or branch (optional)")
        Layout.fillWidth: true
        onAccepted: root.submit()
    }

    buttons: [
        AppButton {
            objectName: "gitCancel"
            text: qsTr("Cancel")
            onClicked: root.close()
        },
        AppButton {
            objectName: "gitAdd"
            text: qsTr("Add")
            variant: "accent"
            onClicked: root.submit()
        }
    ]
}
