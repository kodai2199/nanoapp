import QtQuick
import QtQuick.Layouts
import NanoApp.Controls
import NanoApp.Theme

// Every component of NanoApp.Controls in its states: for pictures (shots.py) and for tests.
Item {
    id: root

    // "dialog", "confirm" or "both" opens that dialog (or the two, side by side) once the page is
    // shown (used for pictures).
    property string openDialog
    // False while a dialog asked for by openDialog is still opening.
    readonly property bool ready: (openDialog !== "dialog" && openDialog !== "both" || plainDialog.opened)
        && (openDialog !== "confirm" && openDialog !== "both" || confirmDialog.opened)
    readonly property bool side: openDialog === "both"
    readonly property var sampleRows: [
        { title: qsTr("Anna Rossi"), subtitle: qsTr("12 runs"), trailing: qsTr("Today") },
        { title: qsTr("Bruno Verdi"), subtitle: qsTr("3 runs"), trailing: qsTr("Yesterday") },
        { title: qsTr("Chiara Neri"), subtitle: qsTr("0 runs"), trailing: "" }
    ]

    implicitWidth: Theme.space7 * 2 * 2 * 2
    implicitHeight: page.implicitHeight + Theme.space5 * 2

    Component.onCompleted: {
        if (openDialog === "dialog" || openDialog === "both")
            plainDialog.open()
        if (openDialog === "confirm" || openDialog === "both")
            confirmDialog.open()
    }

    Rectangle {
        anchors.fill: parent
        color: Theme.surface
    }

    Flickable {
        anchors.fill: parent
        contentWidth: width
        contentHeight: page.implicitHeight + Theme.space5 * 2
        clip: true

        ColumnLayout {
            id: page

            x: Theme.space5
            y: Theme.space5
            width: parent.width - Theme.space5 * 2
            spacing: Theme.space4

            AppPageHeader {
                title: qsTr("Groups")
                path: [qsTr("Anna Rossi")]
                backLabel: qsTr("Back")
                Layout.fillWidth: true

                AppButton {
                    text: qsTr("New group")
                    iconName: "folder-plus"
                    variant: "accent"
                }
            }

            GridLayout {
                columns: 2
                columnSpacing: Theme.space4
                rowSpacing: Theme.space4
                Layout.fillWidth: true

                AppCard {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    Layout.alignment: Qt.AlignTop

                    AppLabel {
                        text: qsTr("Text")
                        role: "strong"
                    }
                    AppLabel {
                        text: qsTr("Display")
                        role: "display"
                    }
                    AppLabel {
                        text: qsTr("Title")
                        role: "title"
                    }
                    AppLabel {
                        text: qsTr("Body text, the default")
                    }
                    AppLabel {
                        text: qsTr("Strong text")
                        role: "strong"
                    }
                    AppLabel {
                        text: qsTr("Muted text for hints")
                        role: "muted"
                    }
                    AppLabel {
                        text: qsTr("Small text for details and captions")
                        role: "small"
                    }
                    AppLabel {
                        text: qsTr("A long line that wraps instead of being cut, so that the whole sentence stays readable.")
                        wrap: true
                        Layout.fillWidth: true
                    }
                    RowLayout {
                        spacing: Theme.space3

                        Icon {
                            name: "settings"
                        }
                        Icon {
                            name: "folder"
                            color: Theme.accent
                        }
                        Icon {
                            name: "trash-2"
                            color: Theme.danger
                        }
                        Icon {
                            name: "flask-conical"
                            color: Theme.textMuted
                            size: Theme.icon * 2
                        }
                        AppBusy {
                        }
                    }
                }

                AppCard {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    Layout.alignment: Qt.AlignTop

                    AppLabel {
                        text: qsTr("Buttons")
                        role: "strong"
                    }
                    RowLayout {
                        spacing: Theme.space2

                        AppButton {
                            text: qsTr("Plain")
                        }
                        AppButton {
                            text: qsTr("Accent")
                            variant: "accent"
                        }
                        AppButton {
                            text: qsTr("Quiet")
                            variant: "quiet"
                        }
                        AppButton {
                            text: qsTr("Danger")
                            variant: "danger"
                        }
                    }
                    RowLayout {
                        spacing: Theme.space2

                        AppButton {
                            text: qsTr("With icon")
                            iconName: "plus"
                        }
                        AppButton {
                            text: qsTr("Saving")
                            variant: "accent"
                            busy: true
                        }
                        AppButton {
                            text: qsTr("Disabled")
                            enabled: false
                        }
                        AppButton {
                            text: qsTr("Disabled accent")
                            variant: "accent"
                            enabled: false
                        }
                    }
                    RowLayout {
                        spacing: Theme.space2

                        AppIconButton {
                            label: qsTr("Settings")
                            iconName: "settings"
                        }
                        AppIconButton {
                            label: qsTr("Add")
                            iconName: "plus"
                            variant: "plain"
                        }
                        AppIconButton {
                            label: qsTr("Remove")
                            iconName: "trash-2"
                            variant: "danger"
                        }
                        AppIconButton {
                            label: qsTr("Search")
                            iconName: "search"
                            enabled: false
                        }
                    }
                    RowLayout {
                        spacing: Theme.space5

                        AppSwitch {
                            text: qsTr("Dark")
                            checked: true
                        }
                        AppSwitch {
                            text: qsTr("Off")
                        }
                        AppSwitch {
                            text: qsTr("Disabled")
                            enabled: false
                        }
                    }
                }

                AppCard {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    Layout.alignment: Qt.AlignTop

                    AppLabel {
                        text: qsTr("Fields")
                        role: "strong"
                    }
                    AppTextField {
                        label: qsTr("Name")
                        placeholderText: qsTr("Type a name")
                        Layout.fillWidth: true
                    }
                    AppTextField {
                        label: qsTr("Folder")
                        text: qsTr("Anna Rossi")
                        errorText: qsTr("A folder with this name already exists.")
                        iconName: "folder"
                        Layout.fillWidth: true
                    }
                    AppTextField {
                        label: qsTr("Disabled")
                        text: qsTr("Cannot change")
                        enabled: false
                        Layout.fillWidth: true
                    }
                    AppSearchField {
                        placeholderText: qsTr("Search")
                        text: qsTr("rossi")
                        clearLabel: qsTr("Clear")
                        Layout.fillWidth: true
                    }
                    AppComboBox {
                        label: qsTr("Language")
                        model: [
                            { value: 1, text: qsTr("English") },
                            { value: 2, text: qsTr("Italiano") }
                        ]
                        currentValue: 2
                        Layout.fillWidth: true
                    }
                }

                AppCard {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    Layout.alignment: Qt.AlignTop
                    padding: 0

                    AppLabel {
                        text: qsTr("Users")
                        role: "strong"
                        Layout.margins: Theme.space4
                    }
                    AppList {
                        label: qsTr("Users")
                        model: root.sampleRows
                        currentIndex: 1
                                        Layout.fillWidth: true
                        delegate: AppListRow {
                            required property var modelData

                            title: modelData.title
                            subtitle: modelData.subtitle
                            trailingText: modelData.trailing
                            iconName: "user"

                            AppIconButton {
                                label: qsTr("Remove")
                                iconName: "trash-2"
                            }
                        }
                    }
                    AppList {
                        label: qsTr("No users")
                        model: []
                        Layout.fillWidth: true
                        emptyItem: AppEmptyState {
                            iconName: "users"
                            title: qsTr("No users yet")
                            text: qsTr("Add the first person who works here.")

                            AppButton {
                                text: qsTr("Add a user")
                                iconName: "user-plus"
                                variant: "accent"
                            }
                        }
                    }
                }
            }

            AppMessage {
                tone: "info"
                text: qsTr("The data folder is in your Documents.")
                closeLabel: qsTr("Close")
                Layout.fillWidth: true
            }
            AppMessage {
                tone: "success"
                text: qsTr("The group was created.")
                Layout.fillWidth: true
            }
            AppMessage {
                tone: "warning"
                text: qsTr("This group holds 12 runs.")
                closeLabel: qsTr("Close")
                Layout.fillWidth: true
            }
            AppMessage {
                tone: "error"
                text: qsTr("The folder could not be moved to the trash.")
                closeLabel: qsTr("Close")
                Layout.fillWidth: true
            }

            RowLayout {
                spacing: Theme.space2

                AppButton {
                    text: qsTr("Open a dialog")
                    onClicked: plainDialog.open()
                }
                AppButton {
                    text: qsTr("Open a confirmation")
                    variant: "danger"
                    onClicked: confirmDialog.open()
                }
            }
        }
    }

    AppDialog {
        id: plainDialog

        anchors.centerIn: root.side ? null : parent
        x: Theme.space6
        y: Theme.space7 * 2
        title: qsTr("New group")
        buttons: [
            AppButton {
                text: qsTr("Cancel")
                onClicked: plainDialog.close()
            },
            AppButton {
                text: qsTr("Create")
                variant: "accent"
                onClicked: plainDialog.close()
            }
        ]

        AppTextField {
            label: qsTr("Name")
            placeholderText: qsTr("Type a name")
            Layout.fillWidth: true
        }
    }

    AppConfirmDialog {
        id: confirmDialog

        anchors.centerIn: root.side ? null : parent
        x: root.width - width - Theme.space6
        y: Theme.space7 * 3
        title: qsTr("Remove this group?")
        message: qsTr("It holds 12 runs. The folder goes to the trash.")
        confirmText: qsTr("Remove")
        cancelText: qsTr("Cancel")
        danger: true
    }
}
