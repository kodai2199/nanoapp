import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "pages"

ApplicationWindow {
    id: mainWindow
    visible: true
    minimumWidth: 600
    minimumHeight: 600

    title: mainStack.currentItem ? mainStack.currentItem.title : NanoApp

    SystemPalette { 
        id: appPalette 
        colorGroup: SystemPalette.Active
    }

    color: appPalette.window

    StackView {
        id: mainStack
        anchors.fill: parent

        initialItem: UserSelectionPage {}
    }

}