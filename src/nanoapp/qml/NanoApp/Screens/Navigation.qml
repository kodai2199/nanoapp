pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The side bar of the frame. At start it lists the users; inside a project it shows the session and what the
// project holds. The foot (Settings, language, appearance) is the same in every state.
AppSidebar {
    id: root
    objectName: "sidebar"
    readonly property alias languageSwitch: languageSwitch
    readonly property alias schemeSwitch: schemeSwitch
    readonly property alias backRow: backRow
    readonly property alias sectionsLabel: sectionsLabel
    readonly property alias instrumentsRow: instrumentsRow
    readonly property alias experimentsRow: experimentsRow
    readonly property alias runsRow: runsRow
    readonly property alias queueDock: queueDock

    name: qsTr("NanoApp")
    property bool inProject: false
    // The screen of users is on: the side bar keeps only its brand and its foot (the screen lists the users).
    property bool selecting: false
    // Why New user is disabled; empty when it is not.
    property string blockedReason
    readonly property var chosen: Users.users.find(user => user.folder === Shell.user)
    // The focus is on a user's row: Enter shows that user's projects.
    readonly property bool onUser: Window.window?.activeFocusItem?.objectName === "userRow"

    // The user's row was activated: Enter or double click.
    signal userOpened(string folder)
    // The user's row was clicked.
    signal userPicked(string folder)
    signal newUser
    signal removeUser(var row)
    signal userMenu(var row, Item anchor, point where)
    signal settings
    signal help
    // A section of the project was chosen: Enter, a click or its key (the frame sets Shell.section).
    signal sectionChosen(string name)
    // a section row's menu asked for (right click, Menu key, Shift+F10): its name, title and key caps, `where` in `anchor`.
    signal sectionMenu(string name, string title, var keys, Item anchor, point where)
    signal back
    // The user and project card was activated: its menu opens at `where` of `anchor`.
    signal cardMenu(Item anchor, point where)
    // Right leaves the side bar for the content.
    signal enterContent
    // Tab order across the frame: the item Tab goes to from the last row of the top part (the start's first
    // item) and the item Shift+Tab goes to from the foot (the start's last one); none inside a project.
    property Item afterTop
    property Item beforeFoot
    // The run bar, when it shows: it comes first in the Tab order, before the first row of the top.
    property RunBar runBar
    readonly property bool barShown: root.runBar !== null && root.runBar.visible
    readonly property Item firstStop: root.inProject ? card : root.selecting ? settingsRow : usersLabel.plus
    readonly property Item lastTop: root.inProject ? (queueDock.visible ? queueDock : runsRow) : newUserRow
    readonly property Item firstFoot: settingsRow
    readonly property Item lastFoot: schemeSwitch


    // Rows of one zone that can take the focus, top to bottom.
    function zone(names) {
        const found = []
        const stack = [root]
        while (stack.length > 0) {
            const item = stack.pop()
            for (const child of item.children) {
                stack.push(child)
                if (names.includes(child.objectName) && child.visible && child.enabled)
                    found.push(child)
            }
        }
        return found.sort((a, b) => a.mapToItem(root, 0, 0).y - b.mapToItem(root, 0, 0).y)
    }

    readonly property var topNames: ["userRow", "newUserRow", "userProjectCard", "backRow", "instrumentsRow", "experimentsRow", "runsRow", "queueDock"]  // lint-ok: a code or a format, not shown
    readonly property var footNames: ["settingsRow", "languageSwitch", "schemeSwitch"]  // lint-ok: a code or a format, not shown

    function focusRow(index) {
        const rows = root.zone(root.topNames)
        if (rows.length > 0)
            rows[Math.max(0, Math.min(index, rows.length - 1))].forceActiveFocus(Qt.TabFocusReason)
    }

    // The chosen user's row, the first one when none is chosen.
    function focusChosen(reason) {
        const rows = root.zone(["userRow"])
        const row = rows.find(item => item.selected) ?? rows[0]
        if (row)
            row.forceActiveFocus(reason ?? Qt.TabFocusReason)
        else
            root.focusRow(0)
    }

    function focusInstruments(reason) {
        const rows = root.zone(["instrumentsRow"])
        if (rows.length > 0)
            rows[0].forceActiveFocus(reason ?? Qt.TabFocusReason)
    }

    // The row of the section that is shown.
    function focusSection(reason) {
        const rows = root.zone(["instrumentsRow", "experimentsRow", "runsRow"])  // lint-ok: a name or a tone code, not shown
        const row = rows.find(item => item.selected) ?? rows[0]
        if (row)
            row.forceActiveFocus(reason ?? Qt.TabFocusReason)
    }

    // Move the focus up or down the rows of the zone it is in.
    function step(by) {
        const focused = Window.window.activeFocusItem
        const current = focused?.objectName === "helpRow" ? settingsRow : focused
        for (const names of [root.topNames, root.footNames]) {
            const items = root.zone(names)
            const at = items.indexOf(current)
            if (at >= 0) {
                items[Math.max(0, Math.min(items.length - 1, at + by))].forceActiveFocus(Qt.TabFocusReason)
                return
            }
        }
    }

    Keys.onPressed: event => {
        if (event.modifiers & (Qt.ControlModifier | Qt.AltModifier))
            return
        const user = Window.window.activeFocusItem
        if (event.key === Qt.Key_Backtab && root.barShown && user === root.firstStop) {
            root.runBar.lastItem.forceActiveFocus(Qt.BacktabFocusReason)
        } else if (event.key === Qt.Key_Up) {
            root.step(-1)
        } else if (event.key === Qt.Key_Down) {
            root.step(1)
        } else if (event.key === Qt.Key_Right && user.objectName !== "schemeSwitch"
                   && user.objectName !== "languageSwitch") {
            root.enterContent()
        } else {
            return
        }
        event.accepted = true
    }

    AppNavLabel {
        id: usersLabel
        visible: !root.inProject && !root.selecting
        text: qsTr("Who is measuring?")
        actionLabel: qsTr("New user")
        actionEnabled: root.blockedReason === ""
        actionReason: root.blockedReason
        onActionClicked: root.newUser()
        // The small "+" is the label's last child; it is the first stop of the Tab order.
        readonly property Item plus: children[children.length - 1] as Item
        Component.onCompleted: plus.objectName = "newUserPlus"
    }
    Repeater {
        model: root.inProject || root.selecting ? [] : Users.users

        AppNavItem {
            id: row

            required property var modelData

            objectName: "userRow"
            title: modelData.name
            subtitle: RunWords.runsLine(modelData.runs, modelData.lastRun)
            initials: modelData.initials
            selected: modelData.folder === Shell.user
            hasMenu: true
            menuLabel: qsTr("User menu")
            onClicked: root.userPicked(modelData.folder)
            onActivated: root.userOpened(modelData.folder)
            onMenuRequested: where => root.userMenu(modelData, row, where)
            Keys.onDeletePressed: root.removeUser(modelData)
        }
    }
    AppNavItem {
        id: newUserRow
        objectName: "newUserRow"
        visible: !root.inProject && !root.selecting
        small: true
        title: qsTr("New user")
        iconName: "user-plus"
        enabled: root.blockedReason === ""
        disabledReason: root.blockedReason
        keys: [KeyLabels.ctrlU]
        KeyNavigation.tab: root.afterTop
        onClicked: root.newUser()
        onActivated: root.newUser()
    }

    // The user and the project: a click or Enter opens its menu (All projects, Change user).
    AppUserProjectCard {
        id: card
        objectName: "userProjectCard"
        visible: root.inProject
        folded: root.folded
        initials: root.chosen?.initials ?? ""
        userName: Shell.userName
        Layout.fillWidth: true
        onClicked: root.cardMenu(card, Qt.point(0, card.height))
        onActivated: root.cardMenu(card, Qt.point(0, card.height))
    }
    // The way out of the project, right under the card.
    AppNavItem {
        id: backRow
        objectName: "backRow"
        visible: root.inProject
        folded: root.folded
        small: true
        title: Shell.section === "overview" ? qsTr("All projects") : qsTr("Overview")
        iconName: "arrow-left"
        keys: [KeyLabels.esc]
        onClicked: root.back()
        onActivated: root.back()
    }
    AppNavLabel {
        id: sectionsLabel
        objectName: "sectionsLabel"
        visible: root.inProject && !root.folded
        text: qsTr("In this project")
        Layout.topMargin: Theme.space3
    }
    AppNavItem {
        id: instrumentsRow
        objectName: "instrumentsRow"
        visible: root.inProject
        title: qsTr("Instruments")
        subtitle: qsTr("What is connected")
        iconName: "cable"
        folded: root.folded
        keys: ["1"]
        selected: Shell.section === "instruments"
        hasMenu: true
        menuLabel: qsTr("Section menu")
        onMenuRequested: where => root.sectionMenu("instruments", title, keys, instrumentsRow, where) // lint-ok: code or format, not shown
        onClicked: root.sectionChosen("instruments")  // lint-ok: a code or a format, not shown
        onActivated: root.sectionChosen("instruments")  // lint-ok: a code or a format, not shown
    }
    AppNavItem {
        id: experimentsRow
        objectName: "experimentsRow"
        visible: root.inProject
        title: qsTr("Experiments")
        subtitle: qsTr("Set up and measure")
        iconName: "flask-conical"
        folded: root.folded
        keys: ["2"]
        selected: Shell.section === "experiments"
        hasMenu: true
        menuLabel: qsTr("Section menu")
        onMenuRequested: where => root.sectionMenu("experiments", title, keys, experimentsRow, where) // lint-ok: code or format, not shown
        running: Run.view.busy
        onClicked: root.sectionChosen("experiments")  // lint-ok: a code or a format, not shown
        onActivated: root.sectionChosen("experiments")  // lint-ok: a code or a format, not shown
    }
    AppNavItem {
        id: runsRow
        objectName: "runsRow"
        visible: root.inProject
        title: qsTr("Runs")
        subtitle: qsTr("Results and notes")
        iconName: "list"
        folded: root.folded
        keys: ["3"]
        selected: Shell.section === "runs"
        hasMenu: true
        menuLabel: qsTr("Section menu")
        onMenuRequested: where => root.sectionMenu("runs", title, keys, runsRow, where) // lint-ok: code or format, not shown
        KeyNavigation.tab: queueDock.visible ? queueDock : root.afterTop
        onClicked: root.sectionChosen("runs")  // lint-ok: a code or a format, not shown
        onActivated: root.sectionChosen("runs")  // lint-ok: a code or a format, not shown
    }
    // The runs queue, one line under the steps while it exists, on every page; it opens the same list as the chip.
    AppNavItem {
        id: queueDock
        objectName: "queueDock"
        visible: root.inProject && QueueWords.exists
        small: true
        titleRole: "detail"  // lint-ok: a role, not shown
        title: QueueWords.dock(root.folded)
        Accessible.name: QueueWords.line(false)
        onClicked: Navigator.open("queue", {})  // lint-ok: a name or a code, not shown
        onActivated: Navigator.open("queue", {})  // lint-ok: a name or a code, not shown
        KeyNavigation.tab: root.afterTop
        Layout.topMargin: Theme.space2

        AppToolTip {
            text: QueueWords.line(false)
            visible: queueDock.hot
        }
    }
    Item {
        visible: root.inProject
        Layout.fillHeight: true
    }

    foot: [
        GridLayout {
            columns: root.folded ? 1 : 2
            columnSpacing: Theme.space1
            rowSpacing: Theme.space1

            AppNavItem {
                id: settingsRow
                objectName: "settingsRow"
                KeyNavigation.backtab: root.beforeFoot
                // Qt ties Tab of that item to this row too, and leaves it so once another is the last one
                property Item tied
                readonly property Item last: root.beforeFoot
                onLastChanged: {
                    if (tied && tied !== last && tied.KeyNavigation.tab === settingsRow)
                        tied.KeyNavigation.tab = null
                    tied = last
                }
                folded: root.folded
                small: true
                title: qsTr("Settings")
                iconName: "settings"
                onClicked: root.settings()
                onActivated: root.settings()
                Layout.fillWidth: true
            }
            // Beside Settings (whose key cap gave way: the Italian title would be cut): the Help sheet (F1). Down and Up treat it as the Settings row.
            AppIconButton {
                objectName: "helpRow"
                label: qsTr("Help")
                iconName: "circle-question-mark"
                onClicked: root.help()
            }
        },
        GridLayout {
            columns: root.folded ? 1 : 2
            columnSpacing: Theme.space2
            rowSpacing: Theme.space2

            AppSegmented {
                id: languageSwitch
                objectName: "languageSwitch"
                stacked: root.folded
                label: qsTr("Language")
                currentValue: Language.language
                model: Language.pair.map(entry => ({ value: entry.code, text: entry.code.toUpperCase() }))
                onActivated: value => Language.setLanguage(value)
                Layout.fillWidth: true
            }
            AppSegmented {
                id: schemeSwitch
                objectName: "schemeSwitch"
                stacked: root.folded
                Keys.onTabPressed: event => {
                    if (root.barShown)
                        root.runBar.firstItem.forceActiveFocus(Qt.TabFocusReason)
                    else if (usersLabel.visible)
                        usersLabel.plus.forceActiveFocus(Qt.TabFocusReason)
                    else if (root.selecting && root.afterTop)
                        root.afterTop.forceActiveFocus(Qt.TabFocusReason)
                    else
                        root.focusRow(0)
                    event.accepted = true
                }
                label: qsTr("Appearance")
                currentValue: Theme.dark ? "dark" : "light"  // lint-ok: a code or a format, not shown
                model: [{ value: "light", text: qsTr("Light"), iconName: "sun" },  // lint-ok: light are codes or formats, not shown
                        { value: "dark", text: qsTr("Dark"), iconName: "moon" }]  // lint-ok: dark are codes or formats, not shown
                onActivated: value => Shell.setScheme(value)
                Layout.fillWidth: true
            }
        }
    ]
}
