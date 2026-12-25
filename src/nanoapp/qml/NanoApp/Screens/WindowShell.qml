pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The window's frame: the side bar, the screens and the status line, in one focus scope that takes the
// keys no field, list or sheet took (`WindowActions` runs them), under the window's own border,
// title bar buttons and resize handles. What is on screen follows `Navigator.screen`.
Item {
    id: root

    required property var win
    readonly property alias frame: frame
    readonly property alias nav: nav
    readonly property alias start: start
    readonly property alias select: select
    // The screens built so far (null before their turn: `need` builds one at once).
    readonly property var overview: overviewLoader.item
    readonly property var instruments: instrumentsLoader.item
    readonly property var runsScreen: runsLoader.item
    readonly property var experiments: experimentsLoader.item
    readonly property var experimentPage: experimentPageLoader.item
    readonly property alias runBar: runBar
    readonly property alias statusLine: statusLine
    readonly property alias notSafeBanner: notSafeBanner
    // The screens after the start and the users are made after the window's first frame, one a turn
    // (`staged`, driven by `WindowContent`), or all in the turn after the window is made. A screen shown before is
    // made at once.
    property bool staged: false
    property bool overviewOn: false
    property bool instrumentsOn: false
    property bool runsOn: false
    property bool experimentsOn: false
    property bool pageOn: false
    // Every screen is made.
    readonly property bool built: overviewLoader.item !== null && instrumentsLoader.item !== null && runsLoader.item !== null
        && experimentsLoader.item !== null && experimentPageLoader.item !== null
    // The screen on show, by the name `need` takes.
    readonly property string showing: root.win.inProject ? (Shell.section === "experiments" && root.win.showsExperimentPage ? "experimentPage" : Shell.section) : ""  // lint-ok: a screen name, not shown
    // The window's other parts a test reaches from here.
    readonly property QtObject finder: root.win?.overlays?.finder ?? null
    readonly property QtObject settings: root.win?.overlays?.settings ?? null

    // Make a screen now, if it is not yet; returns it.
    function need(name) {
        if (name === "overview")
            root.overviewOn = true
        else if (name === "instruments")
            root.instrumentsOn = true
        else if (name === "runs")
            root.runsOn = true
        else if (name === "experiments")
            root.experimentsOn = true
        else if (name === "experimentPage")
            root.pageOn = true
        return root.screen(name)
    }
    // A screen by that name, null if it is not made.
    function screen(name) {
        return name === "runs" ? root.runsScreen : root[name] ?? null
    }
    onShowingChanged: need(root.showing)

    // The runs-queue chip every title line shows (`HeaderChips`, which the controls read without the Bridge).
    Component {
        id: queueChip

        QueueChip {}
    }

    // The chip is there while a queue exists, and not otherwise (the headers hold no room for it then).
    // Never while the window's own parts are being made: a screen made in the middle of that (a Loader
    // inside a Loader's item) loses its keys to the collector, so the first one waits a turn.
    Component.onCompleted: {
        HeaderChips.queue = Qt.binding(() => QueueWords.exists ? queueChip : null)
        Qt.callLater(() => root.need(root.showing))
    }

    // Make the next screen not yet made; false when every one is.
    function buildOne() {
        const next = ["overview", "instruments", "experiments", "runs", "experimentPage"].find(name => !root.screen(name))  // lint-ok: a screen name, not shown
        if (next)
            root.need(next)
        return next !== undefined
    }

    FocusScope {
        id: frame
        objectName: "frame"
        anchors.fill: parent
        focus: true

        // Keys of the whole window; a field, a list or an overlay that takes a key never lets it get
        // here. The mouse's back button arrives as Esc.
        Keys.onPressed: event => {
            if (root.win.overlayOpen)
                return
            event.accepted = root.win.actions.handle(event) || root.win.typed(event)
        }

        ColumnLayout {
            spacing: 0
            anchors.fill: parent

            RunBar {
                id: runBar
                // the run's page tells of the run itself, not of the temperature the queue waits for
                visible: root.win.runGoing && (!root.win.onRunPage || Queue.settling.code !== undefined)
                after: nav.firstStop
                before: nav.lastFoot
                onShowRun: root.win.showRun()
                onVisibleChanged: if (!visible) Qt.callLater(root.win.settle)
                Layout.fillWidth: true
            }
            RowLayout {
                spacing: 0
                Layout.fillWidth: true
                Layout.fillHeight: true

                Navigation {
                    id: nav
                    runBar: runBar
                    inProject: root.win.inProject
        blockedReason: root.win.blocked ? Messages.blocked() : ""
                    folded: root.win.inProject && root.width < Theme.sidebarFoldBelow
                    Layout.fillHeight: true
                    Layout.preferredWidth: folded ? Theme.sidebarFoldedWidth : Theme.sidebarWidth
                    onUserOpened: folder => root.win.chooseUser(folder, true)
                    onUserPicked: folder => root.win.chooseUser(folder, false)
                    onNewUser: root.win.askNewUser()
                    onRemoveUser: row => root.win.overlays.askRemoveUser(row)
                    onUserMenu: (row, anchor, where) => root.win.overlays.openUserMenu(row, anchor, where)
        onCardMenu: (anchor, where) => root.win.overlays.openCardMenu(anchor, where)
        onSectionMenu: (name, title, keys, anchor, where) => root.win.overlays.openSectionMenu(name, title, keys, anchor, where)
                    onSettings: Navigator.open("settings", {}) // lint-ok: a name or a code, not shown
                    onHelp: Navigator.open("help", {}) // lint-ok: a name or a code, not shown
                    onBack: root.win.backRow()
                    onSectionChosen: name => root.win.chooseSection(name)
                    onEnterContent: root.win.focusMain()
                    selecting: root.win.selecting
                    afterTop: root.win.inProject ? root.win.sectionScreen?.firstItem ?? null : root.win.selecting ? select.firstItem : start.firstItem
                    beforeFoot: root.win.inProject ? root.win.sectionScreen?.lastItem ?? null : root.win.selecting ? select.lastItem : start.lastItem
                }
                ColumnLayout {
                    spacing: 0
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    AppBanner {
                        objectName: "leftBanner"
                        rightInset: runBar.visible ? 0 : Theme.titleInsetRight
                        visible: root.win.inProject && root.win.instrumentsMessage !== ""
                        text: root.win.instrumentsMessage
                        actionLabel: qsTr("Close")
                        onAction: {
                            if (root.win.message === root.win.instrumentsMessage)
                                root.win.message = ""  // read: not shown again outside the project
                            root.win.instrumentsMessage = ""
                        }
                        Layout.fillWidth: true
                    }

                    // The instruments live on under the other sections: a NOT safe stays on top of each of them.
                    AppBanner {
                        id: notSafeBanner
                    rightInset: runBar.visible ? 0 : Theme.titleInsetRight
                        objectName: "notSafeBanner"
                        visible: root.win.inProject && Shell.section !== "instruments" && (root.instruments?.notSafe.length ?? 0) > 0
                        text: root.instruments?.notSafeBanner.text ?? ""
                        actionLabel: root.instruments?.notSafeBanner.back ? qsTr("All outputs to 0 V") : qsTr("Try again")
                        onAction: Instruments.zero()
                        Layout.fillWidth: true
                    }
                    Item {
                        Layout.fillWidth: true
                        Layout.fillHeight: true

                        // The whole head band across the full width (the room above the heads and
                        // the crumb row's height), under the screens: an empty stretch of the title bar.
                        AppDragArea {
                            width: parent.width
                            height: Theme.contentPadding + Theme.avatarSizeSmall + Theme.space2
                        }
                        StartScreen {
                            id: start
                            anchors.fill: parent
                            visible: !root.win.inProject && !root.win.selecting
                            message: root.win.message
                            onMessageClosed: root.win.message = ""
                            onSwitchUser: root.win.switchUser()
                            onEntered: root.win.changed()
                            onOpenSettings: Navigator.open("settings", {}) // lint-ok: a name or a code, not shown
                            onNewUser: root.win.askNewUser()
                            onNewProject: root.win.askNewProject()
                onStateChanged: Qt.callLater(root.win.settle)
                            onRemoveProject: row => root.win.overlays.askRemoveProject(row)
                            onProjectMenu: (row, anchor, where) => root.win.overlays.openProjectMenu(row, anchor, where)
                            onEnterSidebar: nav.focusChosen(Qt.TabFocusReason)
                            prevItem: nav.lastTop
                            nextItem: nav.firstFoot
                        }
                        UserSelectScreen {
                            id: select
                            anchors.fill: parent
                            wanted: root.win.selecting
                            leftUser: root.win.previousUser
                            message: root.win.message
                            onMessageClosed: root.win.message = ""
                            onChosen: folder => root.win.chooseFromSelect(folder)
                            onNewUser: root.win.askNewUser()
                            onOpenSettings: Navigator.open("settings", {}) // lint-ok: a name or a code, not shown
                            onRemoveUser: row => root.win.overlays.askRemoveUser(row)
                            onUserMenu: (row, anchor, where) => root.win.overlays.openUserMenu(row, anchor, where)
                            onEnterSidebar: nav.firstFoot.forceActiveFocus(Qt.TabFocusReason)
                            prevItem: nav.lastFoot
                            nextItem: nav.firstFoot
                        }
                        // The screens other than the start and the users are made on their first turn: at once
                        // when shown, else one a turn after the window's first frame (`staged`).
                        Loader {
                            id: overviewLoader
                            anchors.fill: parent
                            visible: root.win.inProject && Shell.section === "overview"
                            active: root.overviewOn
                            sourceComponent: OverviewScreen {
                                windowActions: root.win.actions
                                prevItem: nav.lastTop
                                nextItem: nav.firstFoot
                                onEnterSidebar: nav.focusSection(Qt.TabFocusReason)
                                onGoTo: name => root.win.chooseSection(name)
                                // The experiment's page, its last parameters in the form, Start in focus.
                                onRunAgainAsked: ref => {
                                    root.need("experimentPage").startOnOpen(ref)  // lint-ok: a screen name, not shown
                                    Experiments.open(ref)
                                }
                                onShowRunAsked: root.win.showRun()
                            }
                        }
                        Loader {
                            id: instrumentsLoader
                            anchors.fill: parent
                            visible: root.win.inProject && Shell.section === "instruments"
                            active: root.instrumentsOn
                            sourceComponent: InstrumentsScreen {
                                windowActions: root.win.actions
                                prevItem: nav.lastTop
                                nextItem: nav.firstFoot
                                onEnterSidebar: nav.focusInstruments(Qt.TabFocusReason)
                                onGoTo: name => root.win.chooseSection(name)
                                onLeavingChanged: if (!leaving) {
                                    root.win.changed()
                                    Qt.callLater(() => Navigator.clearToUsers())
                                }
                            }
                        }
                        Loader {
                            id: runsLoader
                            anchors.fill: parent
                            visible: root.win.inProject && Shell.section === "runs"
                            active: root.runsOn
                            sourceComponent: RunsScreen {
                                windowActions: root.win.actions
                                prevItem: nav.lastTop
                                nextItem: nav.firstFoot
                                onEnterSidebar: nav.focusSection(Qt.TabFocusReason)
                                onGoTo: name => root.win.chooseSection(name)
                            }
                        }
                        // The Experiments section: its list, and (step 9 part B) the page of the experiment in
                        // `experimentPageSlot`, shown instead of the list while `showsExperimentPage`.
                        StackLayout {
                            id: experimentsStack
                            objectName: "experimentsStack"
                            anchors.fill: parent
                            visible: root.win.inProject && Shell.section === "experiments"
                            currentIndex: root.win.showsExperimentPage ? 1 : 0

                            Loader {
                                id: experimentsLoader
                                active: root.experimentsOn
                                sourceComponent: ExperimentsScreen {
                                    windowActions: root.win.actions
                                    prevItem: nav.lastTop
                                    nextItem: nav.firstFoot
                                    onEnterSidebar: nav.focusSection(Qt.TabFocusReason)
                                    onGoTo: name => root.win.chooseSection(name)
                                }
                            }
                            Item {
                                id: experimentPageSlot
                                objectName: "experimentPageSlot"

                                Loader {
                                    id: experimentPageLoader
                                    anchors.fill: parent
                                    active: root.pageOn
                                    sourceComponent: ExperimentPage {
                                        windowActions: root.win.actions
                                        prevItem: nav.lastTop
                                        nextItem: nav.firstFoot
                                        onBack: root.win.back()
                                        onGoTo: name => root.win.chooseSection(name)
                                        onEnterSidebar: nav.focusSection(Qt.TabFocusReason)
                                    }
                                }
                            }
                        }
                }
                }
            }
            StatusBar {
                id: statusLine
                win: root.win
                hints: root.win.hintsNow
            }
        }
    }

    // The window's own frame: its 1 px border, the title bar's buttons (above the frame, run
    // bar included) and the resize handles (above both). The dialogs and the splash are in the
    // overlay layer, over all of it.
    Rectangle {
        anchors.fill: parent
        visible: root.win.ownFrame && root.win.visibility === Window.Windowed
        color: Theme.clear
        border.color: Theme.dividerStrong
        border.width: Theme.borderWidth
    }
    AppWindowButtons {
        id: windowButtons
        visible: root.win.ownFrame
        anchors.top: parent.top
        anchors.right: parent.right
    }
    AppResizeFrame {
    }

    Binding {
        target: Theme
        property: "scheme"
        value: Shell.scheme
    }
    Binding {
        target: Theme
        property: "ownFrame"
        value: root.win.ownFrame
    }
    Binding {
        target: Theme
        property: "titleInsetRight"
        value: root.win.ownFrame ? windowButtons.width : 0
    }
    // The traffic lights' room: Qt's safe area tells the bar's height, not their width, so the width is fixed
    // (72) and the height is read.
    Binding {
        target: Theme
        property: "titleInsetLeft"
        value: root.win.ownFrame ? 0 : Theme.trafficLightsWidth
    }
    // The system title bar's height: Qt's safe area, or the standard bar when it reports none.
    Binding {
        target: Theme
        property: "titleInsetTop"
        value: root.win.ownFrame ? 0 : root.win.safeTop > 0 ? root.win.safeTop : Theme.macTitleBarHeight
    }
    Binding {
        target: Theme
        property: "fontFamily"
        value: Shell.fontFamily
        when: Shell.fontFamily !== ""
    }
}
