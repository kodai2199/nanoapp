import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../style"

Dialog {
    id: root

    parent: Overlay.overlay
    anchors.centerIn: parent

    property alias acceptBtn: acceptBtn
    property alias cancelBtn: cancelBtn

    // Custom properties to set the text per dialog
    property string titleText: ""
    property string subtitleText: ""
    property string acceptText: qsTr("OK")
    property string cancelText: qsTr("Cancel")

    default property alias dialogContent: contentContainer.data

    modal: true
    padding: AppTheme.spaceLarge
    
    Overlay.modal: Rectangle {
        color: Qt.rgba(0, 0, 0, 0.7)
        Behavior on opacity { NumberAnimation { duration: 150 } }
    }

    background: Rectangle {
        color: palette.window 
        radius: 12
        border.color: palette.mid
        border.width: 1
    }

    // Unified layout exactly as you designed it
    contentItem: ColumnLayout {
        spacing: AppTheme.spaceMedium

        Text {
            text: root.titleText
            visible: root.titleText !== "" // Hides if no title is provided
            color: palette.windowText
            font.pixelSize: AppTheme.textSubtitle
            font.bold: true
        }

        Text {
            text: root.subtitleText
            visible: root.subtitleText !== ""
            color: palette.text
            opacity: 0.8
            font.pixelSize: AppTheme.textBase
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            textFormat: Text.StyledText
        }

        // --- PLACEHOLDER FOR CUSTOM CONTENT ---
        // Your TextField will automatically be placed inside here
        ColumnLayout {
            id: contentContainer
            Layout.fillWidth: true
            spacing: AppTheme.spaceMedium
        }
    }

    footer: Item {
        implicitHeight: 70
        
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: AppTheme.spaceMedium
            anchors.rightMargin: AppTheme.spaceMedium
            anchors.bottomMargin: AppTheme.spaceMedium
            spacing: AppTheme.spaceMedium

            Item { Layout.fillWidth: true } 

            NanoButton {
                id: cancelBtn
                text: root.cancelText
                isFlat: true
                onClicked: root.reject()
            }

            NanoButton {
                id: acceptBtn
                text: root.acceptText
                role: "primary"
                onClicked: root.accept()
            }
        }
    }
}