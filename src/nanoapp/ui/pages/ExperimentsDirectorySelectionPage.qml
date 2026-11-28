import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Window
import "../components"
import "../style"

Page {
    id: experimentsDirectorySelectionPage

    title: qsTr("Experiments Directories - NanoApp")

    background: Rectangle {
        color: appPalette.window
    }

    // --- WINDOW RESIZING LOGIC ---
    property string userName: ""
    property int oldWindowWidth: 0
    property int oldWindowHeight: 0

    // The desired larger size for the experiments directories view
    property int targetWidth: 850
    property int targetHeight: 650

    Component.onCompleted: {
        if (Window.window) {
            oldWindowWidth = Window.window.width
            oldWindowHeight = Window.window.height

            Window.window.width = targetWidth
            Window.window.height = targetHeight
        }
    }

    function closeExperimentsDirectorySelection() {
        if (Window.window && oldWindowWidth > 0) {
            Window.window.width = oldWindowWidth
            Window.window.height = oldWindowHeight
        }
        mainStack.pop()
    }

    // --- TOP HEADER TOOLBAR ---
    header: ToolBar {
        background: Rectangle { color: appPalette.window }

        RowLayout {
            anchors.fill: parent
            anchors.margins: 12

            NanoButton {
                id: backBtn
                text: qsTr("← Back")
                isFlat: true
                role: "secondary"
                onClicked: closeExperimentsDirectorySelection()
            }

            Item { Layout.fillWidth: true }
        }
    }

    // Use a central container to prevent UI elements from stretching infinitely on large monitors
    ColumnLayout {
        anchors.centerIn: parent
        width: Math.min(parent.width - 48, 760)
        height: Math.min(parent.height - 80, 560)
        spacing: AppTheme.spaceMedium

        // --- TITLE & ACTIONS HEADER SECTION ---
        RowLayout {
            Layout.fillWidth: true
            spacing: AppTheme.spaceMedium

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2

                Text {
                    Layout.fillWidth: true
                    text: userName ? qsTr("Experiments Directories for %1").arg(userName) : qsTr("Experiments Directories")
                    font.pixelSize: AppTheme.textTitle
                    font.weight: 700
                    font.letterSpacing: 1
                    color: appPalette.windowText
                    horizontalAlignment: Text.AlignLeft
                    elide: Text.ElideRight
                }

                Text {
                    Layout.fillWidth: true
                    text: qsTr("Organize and manage your experiment subdirectories below.")
                    font.pixelSize: AppTheme.textBase
                    color: appPalette.text
                    opacity: 0.65
                    elide: Text.ElideRight
                }
            }

            ToolButton {
                id: addDirectoryBtn
                icon.source: "../assets/plus-circle-fill.svg"
                icon.color: addDirectoryBtn.hovered ? appPalette.highlight : appPalette.windowText
                icon.width: AppTheme.spaceLarge
                icon.height: AppTheme.spaceLarge

                HoverHandler {
                    cursorShape: Qt.PointingHandCursor
                }

                ToolTip.visible: hovered
                ToolTip.text: qsTr("New Experiments Directory")
                ToolTip.delay: 500

                background: Item {}

                onClicked: {
                    newDirectoryInput.text = ""
                    newDirectoryDialog.open()
                }
            }
        }

        // --- EXPERIMENTS DIRECTORIES LIST SECTION ---
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            implicitHeight: 350

            ListView {
                id: directoryList
                anchors.fill: parent
                clip: true
                spacing: AppTheme.spaceSmall

                model: experimentsDirectoryManager.directories

                ScrollBar.vertical: ScrollBar {
                    id: verticalScrollBar
                    policy: ScrollBar.AsNeeded
                }

                Text {
                    anchors.centerIn: parent
                    visible: directoryList.count === 0
                    text: qsTr("No experiments directories available in this directory.\nClick the '+' button above to create one.")
                    color: appPalette.text
                    opacity: 0.6
                    font.pixelSize: AppTheme.textBase
                    wrapMode: Text.WordWrap
                    horizontalAlignment: Text.AlignHCenter
                    width: parent.width * 0.8
                }

                delegate: Rectangle {
                    id: itemRoot
                    width: ListView.view.width - (verticalScrollBar.visible ? verticalScrollBar.width + 4 : 0)
                    height: 52
                    radius: 8

                    color: {
                        if (itemMouseArea.containsMouse) {
                            return Qt.darker(appPalette.alternateBase, 1.08)
                        }
                        return index % 2 === 1 ? Qt.darker(appPalette.base, 1.03) : appPalette.base
                    }
                    border.color: itemMouseArea.containsMouse ? appPalette.highlight : appPalette.mid
                    border.width: 1

                    Behavior on color { ColorAnimation { duration: 100 } }
                    Behavior on border.color { ColorAnimation { duration: 100 } }

                    MouseArea {
                        id: itemMouseArea
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            experimentsDirectoryManager.selectDirectory(modelData.name)
                        }
                    }

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: AppTheme.spaceMedium
                        anchors.rightMargin: AppTheme.spaceMedium
                        spacing: AppTheme.spaceMedium

                        // Directory Title
                        Text {
                            text: modelData.name
                            color: appPalette.text
                            font.bold: true
                            font.pixelSize: AppTheme.textBase
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                        }

                        // Experiment Count Badge
                        Rectangle {
                            color: Qt.alpha(appPalette.text, 0.08)
                            radius: 12
                            implicitWidth: badgeLabel.implicitWidth + 16
                            implicitHeight: 22

                            Text {
                                id: badgeLabel
                                anchors.centerIn: parent
                                text: qsTr("%1 Experiments").arg(modelData.experimentCount)
                                color: appPalette.text
                                font.pixelSize: AppTheme.textSmall
                                opacity: 0.75
                            }
                        }

                        // Last Modified Date
                        Text {
                            text: modelData.lastEdited || ""
                            color: appPalette.text
                            opacity: 0.55
                            font.pixelSize: AppTheme.textSmall
                            Layout.alignment: Qt.AlignVCenter
                        }

                        // Delete Button
                        ToolButton {
                            id: deleteBtn
                            icon.source: "../assets/trash-fill.svg"
                            icon.color: deleteBtn.hovered ? "#F44336" : appPalette.text
                            icon.width: AppTheme.spaceLarge
                            icon.height: AppTheme.spaceLarge
                            background: Item {}
                            opacity: deleteBtn.hovered ? 1.0 : 0.6

                            HoverHandler { cursorShape: Qt.PointingHandCursor }

                            ToolTip.visible: hovered
                            ToolTip.text: qsTr("Delete Experiments Directory")
                            ToolTip.delay: 500

                            onClicked: {
                                deleteDialog.directoryToDelete = modelData.name
                                deleteDialog.open()
                            }
                        }
                    }
                }
            }

            // Bottom scroll gradient indicator showing visual cue when more elements exist below
            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                height: 24
                visible: directoryList.count > 0 && !directoryList.atYEnd
                gradient: Gradient {
                    GradientStop { position: 0.0; color: "transparent" }
                    GradientStop { position: 1.0; color: Qt.alpha(appPalette.window, 0.85) }
                }
            }
        }
    }

    // --- FOOTER INFO SECTION ---
    Text {
        anchors.bottom: parent.bottom
        anchors.bottomMargin: AppTheme.spaceSmall
        anchors.horizontalCenter: parent.horizontalCenter
        text: qsTr("Current working directory: %1").arg(settingsStore ? settingsStore.baseDir : "")
        color: appPalette.placeholderText
        font.pixelSize: AppTheme.textSmall
        font.underline: dirMouseArea.containsMouse

        ToolTip.visible: dirMouseArea.containsMouse
        ToolTip.text: qsTr("Open the directory")
        ToolTip.delay: 500

        MouseArea {
            id: dirMouseArea
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            hoverEnabled: true

            onClicked: {
                userDirectoryManager.openBaseDirectory()
            }
        }
    }

    // --- DIALOGS SECTION ---
    NanoDialog {
        id: newDirectoryDialog
        width: 380

        titleText: qsTr("New Experiments Directory")
        subtitleText: qsTr("Enter a name for the new experiments directory:")
        acceptText: qsTr("Create")

        onOpened: {
            newDirectoryInput.text = ""
            newDirectoryInput.forceActiveFocus()
        }

        TextField {
            id: newDirectoryInput
            Layout.fillWidth: true
            Layout.minimumHeight: 45
            placeholderText: qsTr("Experiments Directory Name (e.g. Trial_01)")
            color: palette.windowText
            font.pixelSize: AppTheme.textBig
            verticalAlignment: TextInput.AlignVCenter

            leftPadding: AppTheme.spaceMedium
            rightPadding: AppTheme.spaceMedium

            background: Rectangle {
                color: palette.base
                radius: 8
                border.color: newDirectoryInput.activeFocus ? palette.highlight : palette.mid
                border.width: newDirectoryInput.activeFocus ? 2 : 1

                Behavior on border.color { ColorAnimation { duration: 150 } }
            }

            Keys.onReturnPressed: newDirectoryDialog.accept()
            Keys.onEnterPressed: newDirectoryDialog.accept()
        }

        onAccepted: {
            let name = newDirectoryInput.text.trim()
            if (name.length > 0) {
                experimentsDirectoryManager.createDirectory(name)
            }
        }
    }

    NanoDialog {
        id: deleteDialog
        width: 380

        property string directoryToDelete: ""

        titleText: qsTr("Delete Experiments Directory")
        subtitleText: qsTr("Are you sure you want to delete '<b>%1</b>' and all its contents? This action cannot be undone.").arg(directoryToDelete)
        acceptText: qsTr("Delete")

        acceptBtn.role: "danger"

        onAccepted: {
            if (directoryToDelete.length > 0) {
                experimentsDirectoryManager.deleteDirectory(directoryToDelete)
            }
        }
    }
}
