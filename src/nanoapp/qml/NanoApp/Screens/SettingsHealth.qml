pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The Health page: the Doctor (what this computer has and lacks, one line per check: a mark and a
// word for its state, not colour alone, what was found and, where one exists, a way to act; the
// checks run each time the page opens), the icons, and the updates (which version this is, whether
// a newer one is out, and how to get it: the app updates itself (`self`), the release page is
// opened (`page`), or a command is run (`command`)). One message line serves them all.
ColumnLayout {
    id: root

    // True while this page is the one shown: it checks each time it is.
    property bool active: false
    // What the last action did, one sentence ("" none).
    property string notice
    readonly property bool out: (Health.available.version ?? "") !== ""

    function openPage(url: string): void {
        Qt.openUrlExternally(url)
    }

    onActiveChanged: {
        root.notice = ""
        if (active)
            Health.checkAgain()
    }

    objectName: "settingsHealth"
    spacing: Theme.space3
    Layout.fillWidth: true

    Connections {
        target: Health

        function onDone(action: string, detail: string): void {
            root.notice = SettingsWords.doctorDone(action, detail)
        }
    }

    RowLayout {
        spacing: Theme.space2
        Layout.fillWidth: true

        AppLabel {
            objectName: "doctorHeading"
            text: qsTr("NanoApp %1 · %2").arg(Health.appVersion).arg(SettingsWords.systemName(Health.system))
            role: "name"
            Layout.fillWidth: true
        }

        AppBusy {
            visible: Health.busy
            running: Health.busy
            size: Theme.iconMedium
            Accessible.name: qsTr("Checking")
        }
    }

    AppLabel {
        text: qsTr("Doctor")
        role: "name"
        Layout.fillWidth: true
    }

    Flow {
        spacing: Theme.space2
        Layout.fillWidth: true

        AppButton {
            objectName: "copyReport"
            text: qsTr("Copy the report")
            enabled: Health.checks.length > 0
            onClicked: {
                root.notice = ""
                Health.copyReport()
            }
        }

        AppButton {
            objectName: "checkAgain"
            text: qsTr("Check again")
            enabled: !Health.busy
            onClicked: {
                root.notice = ""
                Health.checkAgain()
            }
        }
    }

    AppMessage {
        objectName: "doctorMessage"
        visible: root.notice === "" && Messages.has(Health.message)
        tone: "error"
        text: Messages.said(Health.message)
        Layout.fillWidth: true
    }

    AppMessage {
        objectName: "doctorNotice"
        visible: root.notice !== ""
        tone: "success"
        text: root.notice
        closeLabel: qsTr("Close")
        onClosed: root.notice = ""
        Layout.fillWidth: true
    }

    AppLabel {
        visible: Health.checks.length === 0 && Health.busy
        text: qsTr("Checking…")
        role: "detail"
        Layout.fillWidth: true
    }

    ColumnLayout {
        spacing: 0
        Layout.fillWidth: true

        Repeater {
            // A plugin made for this system is no news (the report still says it).
            model: Health.checks.filter(entry => entry.code !== "system-declared")

            RowLayout {
                id: line

                required property var modelData
                readonly property var words: SettingsWords.check(modelData)
                readonly property string stateWord: SettingsWords.checkState(modelData.state)

                objectName: "doctorLine"
                spacing: Theme.space3
                Layout.fillWidth: true
                Layout.topMargin: Theme.space2
                Layout.bottomMargin: Theme.space2
                Accessible.role: Accessible.StaticText
                Accessible.name: [words.title, stateWord, words.text].join(", ")

                Icon {
                    name: SettingsWords.checkIcon(line.modelData.state)
                    size: Theme.iconSmall
                    color: line.modelData.state === "ok" ? Theme.success
                        : line.modelData.state === "warning" ? Theme.warning
                        : line.modelData.state === "missing" ? Theme.danger : Theme.textMuted
                    Layout.alignment: Qt.AlignTop
                    Layout.topMargin: Theme.space1
                }

                ColumnLayout {
                    spacing: Theme.space1
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0

                    RowLayout {
                        spacing: Theme.space2

                        AppLabel {
                            objectName: "doctorTitle"
                            text: line.words.title
                            role: "name"
                            elide: Text.ElideRight
                            Layout.maximumWidth: Theme.finderWidth / 2
                        }

                        AppLabel {
                            objectName: "doctorState"
                            text: line.stateWord
                            role: "detail"
                        }
                    }

                    AppLabel {
                        objectName: "doctorText"
                        text: line.words.text
                        role: "detail"
                        wrap: true
                        Layout.fillWidth: true
                        Layout.preferredWidth: 0
                    }
                }

                AppButton {
                    objectName: "doctorAct"
                    visible: (line.words.action ?? "") !== ""
                    text: line.words.actionText ?? ""
                    small: true
                    Layout.alignment: Qt.AlignTop
                    onClicked: root.openPage(line.words.url)
                }
            }
        }

        Rectangle {
            color: Theme.divider
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.borderWidth
            Layout.topMargin: Theme.space2
        }
    }

    AppSettingRow {
        title: qsTr("Icons")
        note: qsTr("To start NanoApp from your applications menu.")

        AppButton {
            objectName: "makeIcons"
            text: qsTr("Make the icons")
            enabled: !Health.busy
            onClicked: {
                root.notice = ""
                Health.makeShortcuts()
            }
        }
    }

    Rectangle {
        color: Theme.divider
        Layout.fillWidth: true
        Layout.preferredHeight: Theme.borderWidth
        Layout.topMargin: Theme.space2
    }

    AppLabel {
        text: qsTr("Updates")
        role: "name"
        Layout.topMargin: Theme.space3
        Layout.fillWidth: true
    }

    AppSettingRow {
        title: qsTr("New versions")
        note: qsTr("NanoApp asks GitHub once a day, and says nothing when it cannot. Nothing is installed without your click.")
        Layout.bottomMargin: Theme.space3

        AppSwitch {
            objectName: "updatesEnabled"
            label: qsTr("Look for a new version once a day")
            checked: Health.enabled
            onToggled: Health.setEnabled(checked)
        }
    }

    AppStateDot {
        objectName: "updatesState"
        status: Health.checking ? "busy" : root.out ? "accent" : Health.enabled ? "ok" : "idle"
        text: Health.checking ? qsTr("Looking for a new version…")
            : root.out ? qsTr("NanoApp %1 is out. You have %2.").arg(Health.available.version).arg(Shell.version)
            : Health.enabled ? qsTr("NanoApp is up to date.") : qsTr("Not looking for a new version.")
        Layout.fillWidth: true
    }

    RowLayout {
        spacing: Theme.space2
        visible: root.out && Health.how === "self"
        Layout.fillWidth: true

        AppButton {
            objectName: "updateNow"
            text: qsTr("Update to %1").arg(Health.available.version ?? "")
            variant: "accent"
            enabled: Health.canUpdate
            onClicked: Health.update()
        }

        AppBusy {
            visible: Health.preparing
            running: Health.preparing
            size: Theme.iconMedium
            Accessible.name: qsTr("Getting ready")
        }
    }

    AppButton {
        objectName: "settingsUpdatePage"
        visible: root.out && Health.how === "page"
        text: qsTr("Open the release page")
        variant: "accent"
        onClicked: Health.openPage()
    }

    ColumnLayout {
        spacing: Theme.space2
        visible: root.out && Health.how === "command"
        Layout.fillWidth: true

        AppLabel {
            text: qsTr("Update NanoApp with this command:")
            role: "detail"
            wrap: true
            Layout.fillWidth: true
        }

        AppTextField {
            objectName: "settingsUpdateCommand"
            label: qsTr("Command")
            text: Health.command
            readOnly: true
            field.selectByMouse: true
            Layout.fillWidth: true
        }
    }
}
