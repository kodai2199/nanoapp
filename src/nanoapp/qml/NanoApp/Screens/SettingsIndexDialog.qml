pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The plugin index (Browse…): each plugin's name, what it does, first party or community, and its
// state or an Install button. A community plugin's code is not ours: its entry says so before Install.
// The first line says where the list comes from. Install is the Plugins bridge's add from Git.
AppDialog {
    id: root

    // The text of `words` ({en, it}) in the app's language.
    function inLanguage(words: var): string {
        return words[Language.language] ?? words.en
    }

    objectName: "indexDialog"
    title: qsTr("Browse plugins")
    initialFocus: closeButton

    AppLabel {
        objectName: "indexSource"
        text: SettingsWords.indexSource(Plugins.index, Language.language)
        role: "detail"
        wrap: true
        Layout.fillWidth: true
    }

    AppBusy {
        visible: Plugins.busy
        running: Plugins.busy
        size: Theme.iconMedium
        Accessible.name: qsTr("Working")
    }

    AppLabel {
        objectName: "indexError"
        visible: Messages.has(Plugins.message)
        text: Messages.said(Plugins.message)
        role: "detail"
        color: Theme.danger
        wrap: true
        Layout.fillWidth: true
    }

    Repeater {
        model: Plugins.index.entries ?? []

        ColumnLayout {
            id: row

            required property var modelData
            readonly property bool community: !modelData.firstParty

            objectName: "indexRow"
            spacing: Theme.space1
            Layout.fillWidth: true

            RowLayout {
                spacing: Theme.space2

                AppLabel {
                    objectName: "indexName"
                    text: root.inLanguage(row.modelData.name)
                    role: "name"
                    elide: Text.ElideRight
                    Layout.fillWidth: true
                }

                AppTag {
                    objectName: "indexKind"
                    text: row.community ? qsTr("Community") : qsTr("First party")
                    tone: "neutral"
                }
            }

            AppLabel {
                objectName: "indexAbout"
                text: root.inLanguage(row.modelData.description)
                role: "detail"
                wrap: true
                Layout.fillWidth: true
            }

            AppLabel {
                objectName: "indexWarning"
                visible: row.community && row.modelData.state === "install"
                text: qsTr("Its code runs on this computer with your rights. Install it only if you trust its author.")
                role: "detail"
                color: Theme.danger
                wrap: true
                Layout.fillWidth: true
            }

            AppButton {
                objectName: "indexInstall"
                visible: row.modelData.state === "install"
                text: qsTr("Install")
                variant: "accent"
                small: true
                enabled: !Plugins.busy
                Layout.alignment: Qt.AlignLeft
                onClicked: Plugins.install(row.modelData.id)
            }

            AppLabel {
                objectName: "indexState"
                visible: row.modelData.state !== "install"
                text: SettingsWords.indexState(row.modelData)
                role: "detail"
                Layout.fillWidth: true
            }
        }
    }

    buttons: [
        AppButton {
            id: closeButton

            objectName: "indexClose"
            text: qsTr("Close")
            onClicked: root.close()
        }
    ]
}
