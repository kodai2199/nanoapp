import QtQuick
import NanoApp.Controls

// The experiments of the group. A place holder until step 9 of M6 puts the list and the run page here;
// until then it says there is nothing to choose from. It takes no focus: the side bar keeps it.
FocusScope {
    id: root
    objectName: "experimentsScreen"

    // Tab order across the frame (nothing here takes the focus).
    property Item prevItem
    property Item nextItem
    readonly property Item firstItem: null
    readonly property Item lastItem: null
    readonly property bool overlayOpen: false
    readonly property var hints: [{ keys: ["1", "2", "3"], label: qsTr("sections") }]
    signal enterSidebar

    function focusMain(reason) {
        return false
    }

    AppEmptyState {
        objectName: "experimentsEmpty"
        anchors.fill: parent
        iconName: "flask-conical"
        title: qsTr("Experiments")
        text: qsTr("Nothing to choose from yet")
    }
}
