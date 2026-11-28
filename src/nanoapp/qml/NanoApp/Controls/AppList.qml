import QtQuick
import QtQuick.Controls.Basic
import NanoApp.Theme

// A list with keyboard selection: Up, Down, Home and End move, Enter emits activated(index).
FocusScope {
    id: root

    // The accessible name of the list.
    required property string label
    property alias model: view.model
    property alias delegate: view.delegate
    property alias currentIndex: view.currentIndex
    property alias count: view.count
    property alias view: view
    // The corner radius of the card the list fills; its first and last rows are rounded to match.
    property real cornerRadius: 0
    // Shown in place of the rows while the model is empty.
    property Component emptyItem
    signal activated(int index)

    implicitWidth: Theme.space7 * 2 * 2
    implicitHeight: view.count > 0 ? view.contentHeight : Theme.rowHeight * 2 * 2
    activeFocusOnTab: true
    Accessible.role: Accessible.List
    Accessible.name: label

    ListView {
        id: view

        // Raised by a row that is double-clicked.
        signal rowActivated(int index)
        // Read by the rows.
        readonly property real cornerRadius: root.cornerRadius

        anchors.fill: parent
        focus: true
        clip: true
        keyNavigationEnabled: false
        boundsBehavior: Flickable.StopAtBounds
        currentIndex: 0
        onCurrentIndexChanged: positionViewAtIndex(currentIndex, ListView.Contain)
        onRowActivated: index => root.activated(index)
        ScrollBar.vertical: AppScrollBar {
        }

        Keys.onPressed: event => {
            switch (event.key) {
            case Qt.Key_Up:
                currentIndex = Math.max(0, currentIndex - 1)
                break
            case Qt.Key_Down:
                currentIndex = Math.min(count - 1, currentIndex + 1)
                break
            case Qt.Key_Home:
                currentIndex = 0
                break
            case Qt.Key_End:
                currentIndex = count - 1
                break
            case Qt.Key_Return:
            case Qt.Key_Enter:
                if (count > 0)
                    root.activated(currentIndex)
                break
            default:
                return
            }
            event.accepted = true
        }
    }

    Loader {
        anchors.fill: parent
        active: view.count === 0
        sourceComponent: root.emptyItem
    }

    FocusRing {
        visible: root.activeFocus && view.count === 0
        outside: false
        controlRadius: Theme.radiusMedium
    }
}
