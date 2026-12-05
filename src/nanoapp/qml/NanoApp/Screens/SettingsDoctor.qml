import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The Doctor page: what this computer has and lacks. One line per check, a mark and a word for its
// state (not colour alone), what it found and, where one exists, a way to act. It checks when the
// page opens.
ColumnLayout {
    id: root

    // True while this page is the one shown: it checks each time it is.
    property bool active: false
    // What the last action did, one sentence ("" none).
    property string notice

    function openPage(url: string): void {
        Qt.openUrlExternally(url)
    }

    onActiveChanged: {
        root.notice = ""
        if (active)
            Doctor.checkAgain()
    }

    objectName: "settingsDoctor"
    spacing: Theme.space3
    Layout.fillWidth: true

    Connections {
        target: Doctor

        function onDone(action: string, detail: string): void {
            root.notice = SettingsWords.doctorDone(action, detail)
        }
    }

    RowLayout {
        spacing: Theme.space2
        Layout.fillWidth: true

        AppLabel {
            objectName: "doctorHeading"
            text: qsTr("NanoApp %1 · %2").arg(Doctor.appVersion).arg(SettingsWords.systemName(Doctor.system))
            role: "name"
            Layout.fillWidth: true
        }

        AppBusy {
            objectName: "doctorBusy"
            visible: Doctor.busy
            running: Doctor.busy
            size: Theme.iconMedium
            Accessible.name: qsTr("Checking")
        }
    }

    Flow {
        spacing: Theme.space2
        Layout.fillWidth: true

        AppButton {
            objectName: "copyReport"
            text: qsTr("Copy the report")
            enabled: Doctor.checks.length > 0
            onClicked: {
                root.notice = ""
                Doctor.copyReport()
            }
        }

        AppButton {
            objectName: "checkAgain"
            text: qsTr("Check again")
            enabled: !Doctor.busy
            onClicked: {
                root.notice = ""
                Doctor.checkAgain()
            }
        }
    }

    AppMessage {
        objectName: "doctorMessage"
        visible: root.notice === "" && (Doctor.message.code ?? "") !== ""
        tone: "error"
        text: SettingsWords.doctorMessage(Doctor.message)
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
        objectName: "doctorWaiting"
        visible: Doctor.checks.length === 0 && Doctor.busy
        text: qsTr("Checking…")
        role: "detail"
        Layout.fillWidth: true
    }

    ColumnLayout {
        spacing: 0
        Layout.fillWidth: true

        Repeater {
            // A plugin made for this system is no news (the report still says it).
            model: Doctor.checks.filter(entry => entry.code !== "system-declared") // lint-ok: a check code, not shown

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
                    objectName: "doctorMark"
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
            enabled: !Doctor.busy
            onClicked: {
                root.notice = ""
                Doctor.makeShortcuts()
            }
        }
    }
}
