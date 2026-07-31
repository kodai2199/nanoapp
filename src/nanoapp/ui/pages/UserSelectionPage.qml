import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../components"
import "../style"

Page {
    title: qsTr("User Selection - NanoApp")
    background: Rectangle { color: appPalette.window }

    NanoDialog {
        id: newUserDialog
        width: 380
        anchors.centerIn: parent

        titleText: qsTr("Create new user")
        subtitleText: qsTr("Enter a username for the new profile:")
        acceptText: qsTr("Create")

        onAccepted: {
            let newName = usernameInput.text.trim()
            if (newName !== "") {
                userDirectoryManager.createUser(newName)
            }
        }

        onOpened: {
            usernameInput.text = ""
            usernameInput.forceActiveFocus()
        }

        TextField {
            id: usernameInput
            Layout.fillWidth: true
            Layout.minimumHeight: 45 
            placeholderText: qsTr("e.g. Alice")
            color: palette.windowText
            font.pixelSize: AppTheme.textBig
            verticalAlignment: TextInput.AlignVCenter
            
            leftPadding: AppTheme.spaceMedium
            rightPadding: AppTheme.spaceMedium
            
            background: Rectangle {
                color: palette.base
                radius: 8
                border.color: usernameInput.activeFocus ? palette.highlight : palette.mid
                border.width: usernameInput.activeFocus ? 2 : 1
                
                Behavior on border.color { ColorAnimation { duration: 150 } }
            }
            
            Keys.onReturnPressed: newUserDialog.accept()
            Keys.onEnterPressed: newUserDialog.accept()
        }
    }

    NanoDialog {
        id: deleteUserDialog
        width: 380
        anchors.centerIn: parent

        property string targetUsername: ""
        property bool isLoading: true
        property string finalMessage: ""
        property string resultUsername: ""
        acceptBtn.role: "danger"

        titleText: qsTr("Delete user %1").arg(targetUsername)
        subtitleText: isLoading ? qsTr("Computing user statistics...") : finalMessage
        acceptText: qsTr("Delete")

        onAccepted: {
            if (resultUsername == targetUsername) {
                userDirectoryManager.deleteUser(targetUsername)
            }
        }

        Connections {
                target: userDirectoryManager
                
                function onUserDataSizeReady(result) {
                    deleteUserDialog.finalMessage = result.elements == 0 ? qsTr("This user has <b>no data</b> saved on NanoApp. Do you want to delete this user?") : qsTr("This user has <b>%n</b> files and directories saved with NanoApp, for a size of <b>%1</b>. Are you sure you want to delete this user? This action is irreversible, and the data will be lost.", "", result.elements).arg(result.size)
                    deleteUserDialog.isLoading = false
                    deleteUserDialog.resultUsername = result.username
                }
            }

        // When the user opens the dialog, reset the state and tell Python to start
        onOpened: {
            isLoading = true
            userDirectoryManager.userDataSize(deleteUserDialog.targetUsername)
        }

        Loader {
            Layout.fillWidth: true
            // Instantly destroys the old view and loads the new one based on state
            sourceComponent: deleteUserDialog.isLoading ? loadingView : resultView
        }

        Component {
            id: loadingView
            
            ColumnLayout {
                spacing: AppTheme.spaceMedium
                
                Item {
                    Layout.fillWidth: true
                    implicitHeight: 60

                    NanoSpinner {
                        anchors.centerIn: parent
                        // No need to bind "running", as the Loader physically destroys 
                        // this spinner when it's done, stopping it automatically.
                        running: true 
                    }
                }
            }
        }

        Component {
            id: resultView
            
            ColumnLayout {
                spacing: 0
                
                Text {
                    Layout.fillWidth: true
                    text: ""
                    color: palette.windowText
                    wrapMode: Text.WordWrap
                    horizontalAlignment: Text.AlignHCenter
                }
            }
        }
    }

    // Use a central container to prevent UI elements from stretching infinitely on large monitors
    ColumnLayout {
        anchors.centerIn: parent
        // Responsive width: takes up most of the screen on small devices, caps at 450px on desktop
        width: Math.min(parent.width - 48, 450)
        spacing: AppTheme.spaceLarge

        // --- HEADER SECTION ---
        RowLayout {
            Layout.fillWidth: true
            
            Text {
                Layout.fillWidth: true
                text: qsTr("Who is using NanoApp?")
                font.pixelSize: AppTheme.textTitle
                font.weight: 700
                font.letterSpacing: 1
                color: appPalette.windowText
                horizontalAlignment: Text.AlignLeft
            }


            ToolButton {
                id: addUserButton
                icon.source: "../assets/person-fill-add.svg"
                icon.color: addUserButton.hovered ? appPalette.highlight : appPalette.windowText

                HoverHandler {
                    cursorShape: Qt.PointingHandCursor
                }

                icon.width: AppTheme.spaceLarge
                icon.height: AppTheme.spaceLarge

                ToolTip.visible: hovered
                ToolTip.text: qsTr("Add new user")
                ToolTip.delay: 500

                background: Item {}

                onClicked: {
                    newUserDialog.open()
                }
            }

            ToolButton {
                id: settingsButton
                icon.source: "../assets/gear-wide-connected.svg"
                icon.color: settingsButton.hovered ? appPalette.highlight : appPalette.windowText
                
                HoverHandler {
                    cursorShape: Qt.PointingHandCursor
                }
                
                icon.width: AppTheme.spaceLarge
                icon.height: AppTheme.spaceLarge

                ToolTip.visible: hovered
                ToolTip.text: qsTr("Settings")
                ToolTip.delay: 500

                background: Item {}

                onClicked: {
                    // console.log("Settings clicked")
                    mainStack.push("SettingsPage.qml")
                }
            }
        }

        // --- USER LIST SECTION ---
        ListView {
            id: userList
            Layout.fillWidth: true
            // Allow the list to grow up to 400px tall, or 100px when empty for placeholder message
            Layout.preferredHeight: userList.count === 0 ? 100 : Math.min(contentHeight, 400)
            clip: true
            spacing: AppTheme.spaceMedium

            model: userDirectoryManager.users

            Text {
                anchors.centerIn: parent
                visible: userList.count === 0
                text: qsTr("No users available in the current directory. Create one with the button above to proceed.")
                color: appPalette.text
                opacity: 0.6
                font.pixelSize: AppTheme.textBase
                wrapMode: Text.WordWrap
                horizontalAlignment: Text.AlignHCenter
                width: parent.width * 0.8
            }
            
            delegate: Rectangle {
                width: ListView.view.width
                height: 65
                radius: 12
                
                // Subtle hover effect using standard palette colors
                color: mouseArea.containsMouse ? Qt.darker(appPalette.alternateBase, 1.1) : appPalette.alternateBase
                border.color: appPalette.mid
                border.width: 1

                MouseArea {
                    id: mouseArea
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        userDirectoryManager.selectUser(modelData)
                        experimentsDirectoryManager.selectUser(modelData)
                        mainStack.push(Qt.resolvedUrl("ExperimentsDirectorySelectionPage.qml"), {"userName": modelData})
                    }
                }

                RowLayout {
                    anchors.fill: parent
                    anchors.margins: AppTheme.spaceMedium
                    spacing: AppTheme.spaceMedium

                    // Auto-generated Avatar using the user's first initial
                    Rectangle {
                        width: 35
                        height: 35
                        radius: 17.5 // Makes it a perfect circle
                        color: appPalette.highlight
                        
                        Text {
                            anchors.centerIn: parent
                            // Grabs the first letter and capitalizes it
                            text: modelData.charAt(0).toUpperCase() 
                            color: appPalette.highlightedText
                            font.bold: true
                            font.pixelSize: AppTheme.textSubtitle
                        }
                    }

                    // User Name
                    Text {
                        Layout.fillWidth: true
                        text: modelData 
                        color: appPalette.text
                        font.pixelSize: AppTheme.textBig
                        font.bold: true
                    }

                    Item {
                        Layout.fillWidth: true
                    }

                    ToolButton {
                        id: deleteButton
                        icon.source: "../assets/trash-fill.svg"
                        icon.color: deleteButton.hovered ? "#cc0000" : appPalette.button

                        hoverEnabled: true

                        HoverHandler {
                            cursorShape: Qt.PointingHandCursor
                        }

                        icon.width: AppTheme.spaceLarge
                        icon.height: AppTheme.spaceLarge

                        background: Item {}

                        ToolTip.visible: hovered
                        ToolTip.text: qsTr("Delete this user")
                        ToolTip.delay: 500

                        onClicked: {
                            deleteUserDialog.targetUsername = modelData
                            deleteUserDialog.open()
                            //userDirectoryManager.deleteUser(modelData)
                        }
                    }

                }


            }
        }

    }

    Text {
        anchors.bottom: parent.bottom
        anchors.bottomMargin: AppTheme.spaceSmall
        anchors.horizontalCenter: parent.horizontalCenter
        text: qsTr("Current working directory: %1").arg(settingsStore.baseDir)
        color: appPalette.placeholderText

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
                // Call a Python slot that handles the OS-level opening
                userDirectoryManager.openBaseDirectory()
            }
        }
    }

}