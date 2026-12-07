pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The project itself: where it opens. The header names it; the cards (Bench, Experiments, Runs) of the
// M6.5 overview come under it. The way back from every section ends here, and Esc here leaves the project.
FocusScope {
    id: root
    objectName: "overviewScreen"

    // Tab order across the frame: Tab goes on from the last stop, Shift+Tab to the first.
    property Item prevItem
    property Item nextItem
    readonly property bool overlayOpen: false
    readonly property Item firstItem: header.firstLink
    readonly property Item lastItem: header.lastLink
    readonly property var hints: [{ keys: [KeyLabels.esc], label: qsTr("projects") },
                                  { keys: ["1", "2", "3"], label: qsTr("sections") }]  // lint-ok: keys, not shown

    signal enterSidebar

    // Nothing here takes the focus yet: the side bar does.
    function focusMain(reason) {
        return false
    }

    // The column is at most `contentMaxWidth` wide and centred in the area right of the side bar.
    ColumnLayout {
        spacing: 0
        x: Math.max(Theme.space6, (root.width - width) / 2)
        y: Theme.contentPadding
        width: Math.min(root.width - Theme.space6 * 2, Theme.contentMaxWidth)
        height: root.height - Theme.contentPadding

        AppContentHeader {
            id: header
            objectName: "overviewHeader"
            prevItem: root.prevItem
            nextItem: root.nextItem
            initials: Users.users.find(user => user.folder === Shell.user)?.initials ?? ""
            crumbs: [Shell.userName]
            linkedCrumbs: [0]
            onCrumbPicked: Bench.leave()
            title: Shell.project
            subtitle: qsTr("Project")
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space5
        }
        Item {
            objectName: "overviewCards"
            Layout.fillWidth: true
            Layout.fillHeight: true
        }
    }
}
