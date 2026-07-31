import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import QtQuick.Window
import "../components"
import "../style"

Page {
    id: settingsPage
    
    background: Rectangle {
        color: appPalette.window
    }

    // --- WINDOW RESIZING LOGIC ---
    property int oldWindowWidth: 0
    property int oldWindowHeight: 0
    
    // The desired size for the settings view
    property int targetWidth: 700
    property int targetHeight: 650

    Component.onCompleted: {
        // When the view loads, save the exact window size
        if (Window.window) {
            oldWindowWidth = Window.window.width
            oldWindowHeight = Window.window.height
            
            // Expand the OS window to fit the settings
            Window.window.width = targetWidth
            Window.window.height = targetHeight
        }
    }

    // Centralized function to safely restore the window size before exiting
    function closeSettings() {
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
                text: qsTr("\u2190 Back") 
                isFlat: true
                role: "secondary"
                
                onClicked: { 
                    languageController.setLanguage(settingsStore.language)
                    closeSettings()
                }
            }
            
            Item { Layout.fillWidth: true } 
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
            width: Math.min(parent.width * 0.8, 600)
            spacing: AppTheme.spaceMedium
            
            Item { Layout.fillWidth: true; implicitHeight: 20 }

            Text {
                text: qsTr("Settings")
                font.pixelSize: AppTheme.textTitle
                font.weight: 700
                font.letterSpacing: 1
                color: appPalette.text
            }

            // --- A. LANGUAGE SELECTOR ---
            ColumnLayout {
                Layout.fillWidth: true
                spacing: AppTheme.spaceMedium
                
                Text {
                    text: qsTr("Language")
                    font.pixelSize: AppTheme.textSubtitle
                    font.weight: Font.DemiBold
                    color: appPalette.text
                    opacity: 0.7 
                }
                
                RowLayout {
                    Layout.fillWidth: true
                    spacing: AppTheme.spaceLarge
                    
                    ToolButton {
                        icon.source: "../assets/translate.svg"
                        icon.color: appPalette.windowText
                        icon.width: AppTheme.spaceLarge
                        icon.height: AppTheme.spaceLarge
                        background: null
                        enabled: false
                        focusPolicy: Qt.NoFocus
                    }
                    
                    ComboBox {
                        id: languageCombo
                        Layout.fillWidth: true
                        implicitHeight: 40
                        font.pixelSize: AppTheme.textBase
                        hoverEnabled: true

                        model: languageController.availableLanguages
                        textRole: "name" 
                        valueRole: "code"

                        property int popupHighlightIndex: -1

                        function selectLanguageFromStore() {
                            if (typeof settingsStore === "undefined" || !settingsStore || !settingsStore.language || !model) return
                            let targetCode = settingsStore.language
                            for (let i = 0; i < count; i++) {
                                let item = model[i]
                                let code = (item && item.code) ? item.code : valueAt(i)
                                if (code === targetCode) {
                                    currentIndex = i
                                    break
                                }
                            }
                        }

                        Component.onCompleted: selectLanguageFromStore()
                        onModelChanged: selectLanguageFromStore()

                        onActivated: {
                            languageController.setLanguage(currentValue)
                        }

                        // --- First-Letter Keypress Highlight in Popup ---
                        Keys.onPressed: (event) => {
                            if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                                if (popupHighlightIndex >= 0 && popupHighlightIndex < count) {
                                    currentIndex = popupHighlightIndex
                                    activated(currentIndex)
                                    popupMenu.close()
                                    event.accepted = true
                                }
                                return
                            }

                            if (event.text && event.text.length === 1 && event.text.trim().length > 0) {
                                let char = event.text.toLowerCase()
                                for (let i = 0; i < languageCombo.count; i++) {
                                    let txt = languageCombo.textAt(i)
                                    if (txt && txt.toLowerCase().startsWith(char)) {
                                        if (!popupMenu.visible) {
                                            popupMenu.open()
                                        }
                                        popupHighlightIndex = i
                                        event.accepted = true
                                        break
                                    }
                                }
                            }
                        }

                        HoverHandler { cursorShape: Qt.PointingHandCursor }

                        // --- Non-editable Content Display ---
                        contentItem: Text {
                            leftPadding: AppTheme.spaceMedium
                            rightPadding: languageCombo.indicator.width + AppTheme.spaceMedium
                            text: languageCombo.displayText
                            font: languageCombo.font
                            color: appPalette.text
                            verticalAlignment: Text.AlignVCenter
                            elide: Text.ElideRight
                        }

                        // --- Dropdown Arrow Indicator ---
                        indicator: Canvas {
                            x: languageCombo.width - width - AppTheme.spaceMedium
                            y: (languageCombo.height - height) / 2
                            width: 10
                            height: 6
                            contextType: "2d"

                            Connections {
                                target: languageCombo
                                function onHoveredChanged() { languageCombo.indicator.requestPaint() }
                                function onPressedChanged() { languageCombo.indicator.requestPaint() }
                            }

                            onPaint: {
                                var ctx = getContext("2d");
                                ctx.reset();
                                ctx.moveTo(0, 0);
                                ctx.lineTo(width, 0);
                                ctx.lineTo(width / 2, height);
                                ctx.closePath();
                                ctx.fillStyle = languageCombo.hovered ? appPalette.highlight : appPalette.text;
                                ctx.fill();
                            }
                        }

                        // --- Control Background ---
                        background: Rectangle {
                            color: languageCombo.hovered ? Qt.lighter(appPalette.base, 1.05) : appPalette.base
                            border.color: languageCombo.activeFocus ? appPalette.highlight : (languageCombo.hovered ? appPalette.text : appPalette.mid)
                            border.width: languageCombo.activeFocus ? 2 : 1
                            radius: 6

                            Behavior on color { ColorAnimation { duration: 100 } }
                            Behavior on border.color { ColorAnimation { duration: 100 } }
                        }

                        // --- Dropdown Popup Menu ---
                        popup: Popup {
                            id: popupMenu
                            y: languageCombo.height + 4
                            width: languageCombo.width
                            implicitHeight: Math.min(contentItem.implicitHeight + 12, 200)
                            padding: 6

                            onOpened: {
                                languageCombo.popupHighlightIndex = languageCombo.currentIndex
                            }

                            contentItem: ListView {
                                id: popupListView
                                clip: true
                                implicitHeight: contentHeight
                                model: languageCombo.popup.visible ? languageCombo.delegateModel : null
                                currentIndex: languageCombo.popupHighlightIndex

                                ScrollBar.vertical: ScrollBar {}
                            }

                            background: Rectangle {
                                color: appPalette.window
                                border.color: appPalette.mid
                                border.width: 1
                                radius: 8
                            }
                        }

                        // --- Item Delegate ---
                        delegate: ItemDelegate {
                            width: languageCombo.width - 12
                            height: 36
                            highlighted: languageCombo.popupHighlightIndex === index
                            hoverEnabled: true

                            contentItem: Text {
                                text: modelData[languageCombo.textRole] || modelData
                                color: highlighted ? appPalette.highlightedText : appPalette.text
                                font: languageCombo.font
                                elide: Text.ElideRight
                                verticalAlignment: Text.AlignVCenter
                            }

                            background: Rectangle {
                                radius: 4
                                color: highlighted ? appPalette.highlight : (hovered ? appPalette.alternateBase : "transparent")
                            }

                            onClicked: {
                                languageCombo.currentIndex = index
                                languageCombo.activated(index)
                                languageCombo.popup.close()
                            }
                        }
                    }
                }
            }

            // --- B. WORKING DIRECTORY SELECTOR ---
            ColumnLayout {
                Layout.fillWidth: true
                spacing: AppTheme.spaceMedium
                
                Text {
                    text: qsTr("Working Directory")
                    font.pixelSize: AppTheme.textSubtitle
                    font.weight: Font.DemiBold
                    color: appPalette.text
                    opacity: 0.7
                }
                
                RowLayout {
                    Layout.fillWidth: true
                    spacing: AppTheme.spaceLarge
                    
                    TextField {
                        id: workDirField
                        Layout.fillWidth: true
                        readOnly: true
                        font.pixelSize: AppTheme.textBase
                        color: appPalette.text
                        text: settingsStore.baseDir
                        placeholderText: qsTr("Select a folder...")
                        
                        background: Rectangle {
                            color: appPalette.base
                            border.color: appPalette.mid
                            border.width: 1
                            radius: 4
                            opacity: 0.5 
                        }
                    }
                    
                    NanoButton {
                        text: qsTr("Browse...")
                        role: "secondary"
                        onClicked: folderDialog.open()
                    }
                }
            }
        }
    }

    // --- 3. BOTTOM ACTION BAR ---
    footer: ToolBar {
        implicitHeight: footerRow.implicitHeight + (AppTheme.spaceMedium * 2)

        background: Rectangle {
            color: appPalette.window
            
            Rectangle {
                width: parent.width; height: 1
                color: appPalette.mid
                anchors.top: parent.top
                opacity: 0.3
            }
        }
        
        RowLayout {
            id: footerRow
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            anchors.leftMargin: AppTheme.spaceLarge
            anchors.rightMargin: AppTheme.spaceLarge
            
            NanoButton {
                text: qsTr("Reset to Default")
                isFlat: true
                role: "danger"
                onClicked: {
                    // Hook into Python to reset data
                }
            }
            
            Item { Layout.fillWidth: true } 
            
            NanoButton {
                text: qsTr("Save")
                role: "primary"
                onClicked: {
                    if (languageCombo.currentValue !== undefined) {
                        settingsStore.language = languageCombo.currentValue
                    }
                    settingsStore.baseDir = workDirField.text
                    closeSettings()
                }
            }
        }
    }

    // --- NATIVE OS FILE PICKER ---
    // In Qt 6, this dynamically summons the native system folder browser
    FolderDialog {
        id: folderDialog
        title: qsTr("Select Working Directory")
        
        onAccepted: {
            // Qt attaches "file://" or "file:///" to local paths. 
            // We strip it using a Regex to ensure it works on Windows, Mac, and Linux cleanly.
            workDirField.text = selectedFolder.toString().replace(/^(file:\/{2,3})(?=[A-Z]:)/, "").replace(/^(file:\/{2})/, "")
        }
    }
}