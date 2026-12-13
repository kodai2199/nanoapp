pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge
import NanoApp.Screens

// The head of the runs list: the page header with its buttons, and under it the filter, the scope switch and
// the hint about Del. It shows `Runs` and says what was asked as signals.
ColumnLayout {
    id: root

    required property Item prevItem
    required property string subtitle
    required property bool showList
    required property bool noRuns
    required property int selectedCount
    // A run is under the cursor.
    required property bool hasRun
    readonly property alias header: header
    readonly property alias find: find
    readonly property alias exportButton: exportButton
    readonly property alias compareButton: compareButton
    readonly property alias mainButton: mainButton
    readonly property alias scopeSwitch: scopeSwitch

    signal goTo(string section)
    signal openRequested
    signal compareRequested
    signal exportRequested(Item button)
    signal focusMainRequested
    signal tableRequested

    spacing: 0

    AppContentHeader {
        id: header
        objectName: "runsHeader"
        prevItem: root.prevItem
        nextItem: exportButton.enabled ? exportButton : find
        initials: Users.snapshot.users.find(user => user.folder === Shell.snapshot.user)?.initials ?? ""
        crumbs: [Shell.snapshot.userName, Messages.projectCrumb(Shell.snapshot.project)]
        linkedCrumbs: [0, 1]
        onCrumbPicked: index => index === 0 ? Bench.leave() : root.goTo("overview") // lint-ok: code, not shown
        title: qsTr("Runs")
        subtitle: root.subtitle
        Layout.fillWidth: true
        Layout.bottomMargin: Theme.space5

        AppButton {
            id: exportButton
            text: qsTr("Export the list")
            iconName: "external-link"
            large: true
            enabled: root.showList
            KeyNavigation.backtab: header.lastLink ?? root.prevItem
            onClicked: root.exportRequested(exportButton)
        }
        AppButton {
            id: compareButton
            objectName: "compareButton"
            text: qsTr("Compare")
            large: true
            enabled: root.showList && Runs.selection.length > 1
            onClicked: root.compareRequested()
        }
        AppButton {
            id: mainButton
            objectName: "mainButton"
            text: qsTr("Open")
            variant: "accent"
            large: true
            enabled: root.hasRun && root.selectedCount < 2
            keys: [KeyLabels.enter]
            onClicked: root.openRequested()
        }
    }
    RowLayout {
        spacing: Theme.space4
        Layout.fillWidth: true
        Layout.bottomMargin: Theme.space4

        AppSearchField {
            id: find
            objectName: "findField"
            visible: !root.noRuns
            field.objectName: "findInput"
            field.maximumLength: 80
            placeholderText: qsTr("Filter runs")
            clearLabel: qsTr("Clear the filter")
            keys: [KeyLabels.f3]
            Layout.fillWidth: false
            Layout.preferredWidth: Theme.findFieldWidth
            onTextChanged: if (Runs.filter !== text) Runs.filter = text
            onAccepted: root.focusMainRequested()
            Keys.onDownPressed: if (root.showList) root.tableRequested()
        }
        AppSegmented {
            id: scopeSwitch
            objectName: "scopeSwitch"
            label: qsTr("Runs of")
            model: [
                { value: "project", text: scopeThis.text },  // lint-ok: the value project of a choice, not shown
                { value: "all", text: scopeAll.text }  // lint-ok: the value all of a choice, not shown
            ]
            currentValue: Runs.scope
            onActivated: value => Runs.scope = value
            // two equal halves, each wide enough for the longer word (never cut) and its room
            Layout.preferredWidth: 2 * (Math.ceil(Math.max(scopeThis.implicitWidth, scopeAll.implicitWidth)) + Theme.space4 * 2) + padding * 2
        }
        Item {
            Layout.fillWidth: true
        }
        AppLabel {
        visible: root.showList && root.width - Theme.findFieldWidth - scopeSwitch.width - Theme.space4 * 3 >= implicitWidth
        text: Runs.selection.length > 1 ? qsTr("Del moves the selected runs to the trash") : qsTr("Del moves the focused run to the trash")
            color: Theme.textMuted
            elide: Text.ElideLeft
            Layout.maximumWidth: Math.max(0, root.width - Theme.findFieldWidth - scopeSwitch.width - Theme.space4 * 2)
        }
    }

    // The two scope words, measured so the switch is wide enough for the longer (never cut).
    Item {
        Layout.preferredWidth: 0
        Layout.preferredHeight: 0
        clip: true

        AppLabel {
            id: scopeThis

            role: "detail"
            font.weight: Theme.weightBold
            text: qsTr("This project")
        }
        AppLabel {
            id: scopeAll

            role: "detail"
            font.weight: Theme.weightBold
            text: qsTr("All projects")
        }
    }
}
