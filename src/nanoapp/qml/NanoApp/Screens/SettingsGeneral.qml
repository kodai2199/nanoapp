import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// General settings: language, appearance, font, simulated instruments, exports, queue. One hairline between
// rows; each row has `Theme.space3` above and below it.
ColumnLayout {
    id: root

    // The language choice: the sheet puts focus there first.
    property Item firstFocus: languageChoice.field
    readonly property alias appearance: appearance
    readonly property alias simulated: simulated

    objectName: "settingsGeneral"
    spacing: 0
    Layout.fillWidth: true

    AppSettingRow {
        title: qsTr("Language")
        Layout.topMargin: Theme.space3
        Layout.bottomMargin: Theme.space3
        AppComboBox {
            id: languageChoice
            objectName: "settingsLanguage"
            accessibleName: qsTr("Language")
            currentValue: Language.snapshot.language
            model: Language.snapshot.languages.map(entry => ({ value: entry.code, text: entry.name }))
            implicitWidth: Theme.settingChoiceWidth
            onActivated: value => Language.act("setLanguage", {code: value})
        }
    }
    Rectangle {
        color: Theme.divider
        Layout.fillWidth: true
        Layout.preferredHeight: Theme.borderWidth
    }
    AppSettingRow {
        title: qsTr("Appearance")
        note: qsTr("Kept for each user.")
        Layout.topMargin: Theme.space3
        Layout.bottomMargin: Theme.space3
        AppSegmented {
            id: appearance
            objectName: "settingsAppearance"
            label: qsTr("Appearance")
            currentValue: Shell.snapshot.scheme
            model: [{ value: "system", text: qsTr("System") },  // lint-ok: system is a code or a format, not shown
                    { value: "light", text: qsTr("Light") },  // lint-ok: light is a code or a format, not shown
                    { value: "dark", text: qsTr("Dark") }]  // lint-ok: dark is a code or a format, not shown
            implicitWidth: Theme.settingChoiceWidth
            onActivated: value => Shell.act("setScheme", {value})
        }
    }
    Rectangle {
        color: Theme.divider
        Layout.fillWidth: true
        Layout.preferredHeight: Theme.borderWidth
    }
    AppSettingRow {
        objectName: "settingsLandingRow"
        visible: Shell.snapshot.user !== ""
        title: qsTr("When a project opens")
        note: qsTr("Kept for each user.")
        Layout.topMargin: Theme.space3
        Layout.bottomMargin: Theme.space3
        AppComboBox {
            objectName: "settingsLanding"
            accessibleName: qsTr("When a project opens")
            currentValue: Shell.snapshot.landing
            model: [{ value: "overview", text: qsTr("Overview") },  // lint-ok: code overview, not shown
                    { value: "bench", text: qsTr("Bench") },  // lint-ok: code bench, not shown
                    { value: "experiments", text: qsTr("Experiments") },  // lint-ok: code experiments, not shown
                    { value: "runs", text: qsTr("Runs") },  // lint-ok: code runs, not shown
                    { value: "last", text: qsTr("The section I left") }]  // lint-ok: code last, not shown
            implicitWidth: Theme.settingChoiceWidth
            onActivated: value => Shell.act("setLanding", {value})
        }
    }
    Rectangle {
        visible: Shell.snapshot.user !== ""
        color: Theme.divider
        Layout.fillWidth: true
        Layout.preferredHeight: Theme.borderWidth
    }
    AppSettingRow {
        title: qsTr("Font")
        note: qsTr("Inter looks the same on every computer.")
        Layout.topMargin: Theme.space3
        Layout.bottomMargin: Theme.space3
        AppSegmented {
            objectName: "settingsFont"
            label: qsTr("Font")
            currentValue: Shell.snapshot.font
            model: [{ value: "inter", text: qsTr("Inter") }, { value: "system", text: qsTr("System") }]  // lint-ok: inter and system are codes or formats, not shown
            implicitWidth: Theme.settingChoiceWidth
            onActivated: value => Shell.act("setFont", {value})
        }
    }
    Rectangle {
        color: Theme.divider
        Layout.fillWidth: true
        Layout.preferredHeight: Theme.borderWidth
    }
    AppSettingRow {
        title: qsTr("Simulated instruments")
        note: qsTr("For training, and for trying an experiment before touching a sample. Always tagged Simulated.")
        Layout.topMargin: Theme.space3
        Layout.bottomMargin: Theme.space3
        AppSegmented {
            id: simulated
            objectName: "settingsSimulated"
            label: qsTr("Simulated instruments")
            currentValue: Settings.snapshot.showSimulated ? "on" : "off"  // lint-ok: a code or a format, not shown
            model: [{ value: "off", text: qsTr("Off") },  // lint-ok: off is a code or a format, not shown
                    { value: "on", text: qsTr("On") }]  // lint-ok: on is a code or a format, not shown
            implicitWidth: Theme.settingChoiceWidth
            onActivated: value => Settings.act("setShowSimulated", {value: value === "on"})
        }
    }
    Rectangle {
        color: Theme.divider
        Layout.fillWidth: true
        Layout.preferredHeight: Theme.borderWidth
    }
    AppSettingRow {
        title: qsTr("After each run also write")
        note: qsTr("Kept for each user.")
        Layout.topMargin: Theme.space3
        Layout.bottomMargin: Theme.space3
        AppSwitch {
            objectName: "settingsExportCsv"
            label: qsTr("CSV")
            checked: Settings.snapshot.exportCsv
            onToggled: Settings.act("setExport", {kind: "csv", value: checked})
        }
        AppSwitch {
            objectName: "settingsExportPng"
            label: qsTr("PNG")
            checked: Settings.snapshot.exportPng
            onToggled: Settings.act("setExport", {kind: "png", value: checked})
        }
    }
    Rectangle {
        color: Theme.divider
        Layout.fillWidth: true
        Layout.preferredHeight: Theme.borderWidth
    }
    AppSettingRow {
        title: qsTr("Queue")
        Layout.topMargin: Theme.space3
        Layout.bottomMargin: Theme.space3
        AppSwitch {
            objectName: "queueNotificationsSwitch"
            label: qsTr("Tell me when the queue holds or ends")
            checked: Settings.snapshot.queueNotifications
            onToggled: Settings.act("set", {scope: "app", name: "queue_notifications", value: checked})
        }
    }
}
