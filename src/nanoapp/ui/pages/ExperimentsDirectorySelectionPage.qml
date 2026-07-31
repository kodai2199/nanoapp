import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Window
import "../components"
import "../style"

Page {
    id: experimentsDirectorySelectionPage

    property string userName: ""

    background: Rectangle {
        color: appPalette.window
    }

    // --- WINDOW RESIZING LOGIC ---
    property int oldWindowWidth: 0
    property int oldWindowHeight: 0
    
    // The desired larger size for the experiments directories view (to fit tighter/condensed lists)
    property int targetWidth: 850
    property int targetHeight: 650

    Component.onCompleted: {
        if (Window.window) {
            oldWindowWidth = Window.window.width
            oldWindowHeight = Window.window.height
            
            Window.window.width = targetWidth
            Window.window.height = targetHeight
        }

        if (userName) {
            experimentsDirectoryManager.selectUser(userName)
        }
    }

    function closeExperimentsDirectorySelection() {
        if (Window.window && oldWindowWidth > 0) {
            Window.window.width = oldWindowWidth
            Window.window.height = oldWindowHeight
        }
        mainStack.pop()
    }

    // --- 1. TOP HEADER ---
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

            ToolButton {
                id: addDirectoryBtn
                icon.source: "../assets/plus-circle-fill.svg"
                icon.color: addDirectoryBtn.hovered ? appPalette.highlight : appPalette.windowText
                icon.width: AppTheme.spaceLarge
                icon.height: AppTheme.spaceLarge
                background: Item {}

                HoverHandler {
                    cursorShape: Qt.PointingHandCursor
                }

                ToolTip.visible: hovered
                ToolTip.text: qsTr("New Experiments Directory")
                ToolTip.delay: 500

                onClicked: {
                    newDirectoryInput.text = ""
                    newDirectoryDialog.open()
                }
            }
        }
    }

    // --- 2. MAIN CONTENT ---
    ScrollView {
        anchors.fill: parent
        contentWidth: availableWidth
        clip: true

        ColumnLayout {
            anchors.top: parent.top
            anchors.horizontalCenter: parent.horizontalCenter
            width: Math.min(parent.width * 0.9, 760)
            spacing: AppTheme.spaceMedium

            Item { Layout.fillWidth: true; implicitHeight: 12 }

            // Title & Subtitle Header
            ColumnLayout {
                spacing: 4
                Layout.fillWidth: true

                Text {
                    text: userName ? qsTr("Experiments Directories for %1").arg(userName) : qsTr("Experiments Directories")
                    font.pixelSize: AppTheme.textTitle
                    font.weight: 700
                    font.letterSpacing: 1
                    color: appPalette.text
                }

                Text {
                    text: qsTr("Organize and manage your experiment subdirectories below.")
                    font.pixelSize: AppTheme.textBase
                    color: appPalette.text
                    opacity: 0.65
                }
            }

            Item { Layout.fillWidth: true; implicitHeight: 8 }

            // --- EXPERIMENTS DIRECTORIES LIST SECTION ---
            ListView {
                id: directoryList
                Layout.fillWidth: true
                Layout.preferredHeight: directoryList.count === 0 ? 120 : Math.min(contentHeight, 440)
                clip: true
                spacing: AppTheme.spaceSmall

                model: experimentsDirectoryManager.directories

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
                    width: ListView.view.width
                    height: 48
                    radius: 6

                    // Alternating background colors for high readability on dense/long lists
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
                            icon.width: 18
                            icon.height: 18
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

            Item { Layout.fillWidth: true; implicitHeight: 20 }
        }
    }

    // --- CREATE NEW EXPERIMENTS DIRECTORY DIALOG ---
    NanoDialog {
        id: newDirectoryDialog
        titleText: qsTr("New Experiments Directory")
        subtitleText: qsTr("Enter a name for the new experiments directory:")
        acceptText: qsTr("Create")

        TextField {
            id: newDirectoryInput
            Layout.fillWidth: true
            font.pixelSize: AppTheme.textBase
            color: appPalette.text
            placeholderText: qsTr("Experiments Directory Name (e.g. Trial_01)")
            focus: true

            background: Rectangle {
                color: appPalette.base
                border.color: appPalette.mid
                border.width: 1
                radius: 6
            }

            onAccepted: {
                if (newDirectoryInput.text.trim().length > 0) {
                    newDirectoryDialog.accept()
                }
            }
        }

        onAccepted: {
            let name = newDirectoryInput.text.trim()
            if (name.length > 0) {
                experimentsDirectoryManager.createDirectory(name)
            }
        }
    }

    // --- DELETE EXPERIMENTS DIRECTORY CONFIRMATION DIALOG ---
    NanoDialog {
        id: deleteDialog
        property string directoryToDelete: ""

        titleText: qsTr("Delete Experiments Directory")
        subtitleText: qsTr("Are you sure you want to delete '<b>%1</b>' and all its contents?<br>This action cannot be undone.").arg(directoryToDelete)
        acceptText: qsTr("Delete")

        acceptBtn.role: "danger"

        onAccepted: {
            if (directoryToDelete.length > 0) {
                experimentsDirectoryManager.deleteDirectory(directoryToDelete)
            }
        }
    }
}
