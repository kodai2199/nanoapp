pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import NanoApp.Theme
// minimize, maximize or restore, and close, for a window with our own frame (the window
// shows it only then). Close calls `close()` on the window, so the run gate still decides.
Row {
    id: root
    readonly property var win: Window.window
    readonly property bool maximized: win !== null && win.visibility === Window.Maximized
    objectName: "windowButtons"
    height: Theme.titleBarHeight
    spacing: 0
    component CaptionButton: Button {
        id: control
        required property string iconName
        required property string label
        // Close: danger fill when hovered.
        property bool closing: false
        width: Theme.windowButtonWidth
        height: root.height
        padding: 0
        hoverEnabled: true
        focusPolicy: Qt.NoFocus
        Accessible.name: label
        contentItem: Icon {
            name: control.iconName
            size: Theme.iconSmall
            color: control.closing && control.hovered ? Theme.dangerFillText : Theme.text
        }
        background: Rectangle {
            color: control.closing && control.hovered ? Theme.dangerFill
                : control.down ? Theme.surfacePressed
                : control.hovered ? Theme.surfaceHover
                : Theme.clear
        }
        AppToolTip {
            text: control.label
            visible: control.hovered
        }
    }
    CaptionButton {
        objectName: "windowMinimize"
        iconName: "minus"
        label: qsTr("Minimize")
        onClicked: root.win.showMinimized()
    }
    CaptionButton {
        objectName: "windowMaximize"
        iconName: root.maximized ? "copy" : "square"
        label: root.maximized ? qsTr("Restore") : qsTr("Maximize")
        onClicked: {
            if (root.maximized)
                root.win.showNormal()
            else
                root.win.showMaximized()
        }
    }
    CaptionButton {
        objectName: "windowClose"
        iconName: "x"
        label: qsTr("Close")
        closing: true
        onClicked: root.win.close()
    }
}
