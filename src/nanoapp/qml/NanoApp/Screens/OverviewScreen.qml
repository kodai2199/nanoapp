pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The project itself: where it opens. The header names it and says what to do next (the main button, Enter);
// under it stand three connected cards, Instruments -> Experiments -> Runs. A new project shows them as a checklist:
// the step to do now is ringed, the others dimmed but usable, and each becomes its live card once done. Below
// `stackWidth` of content the cards stand over each other, the arrows point down and the page scrolls. The way
// back from every section ends here, and Esc here leaves the project.
FocusScope {
    id: root
    objectName: "overviewScreen"
    readonly property alias columnFrame: columnFrame

    // Tab order across the frame: Tab goes on from the last stop, Shift+Tab to the first.
    property Item prevItem
    property Item nextItem
    readonly property bool overlayOpen: false
    readonly property Item firstItem: header.firstLink
    readonly property Item lastItem: root.stops.length > 0 ? root.stops[root.stops.length - 1] : header.firstLink

    // Content width below which the cards stack.
    readonly property int stackWidth: 760
    readonly property bool stacked: column.width < root.stackWidth

    OverviewState {
        id: pageInfo
    }

    // The card the next step belongs to.
    readonly property Item nextCard: pageInfo.step === "instruments" ? instrumentsCard : pageInfo.step === "show" ? runsCard : experimentsCard
    readonly property var cards: [instrumentsCard, experimentsCard, runsCard]
    // Every stop of Tab, in order.
    readonly property var stops: [header.firstLink, mainButton, instrumentsCard, instrumentsCard.zeroButton, instrumentsCard.openButton, experimentsCard, experimentsCard.runAgainButton, experimentsCard.chooseButton, runsCard, runsCard.showButton, runsCard.openButton]
        .filter(item => item && item.visible && item.enabled)
    readonly property Item focused: Window.window ? Window.window.activeFocusItem : null
    // The card the focus is in (null: elsewhere).
    readonly property Item cardFocused: root.cards.find(card => card.activeFocus || root.within(card, root.focused)) ?? null
    // What the status line says: Esc and the sections are the window's keys, the cards' arrows and Enter their own.
    readonly property var hints: root.keys.hints
    // What Enter does on the focused card, in words.
    readonly property string cardActionText: root.cardFocused === instrumentsCard ? instrumentsCard.actionText
        : root.cardFocused === experimentsCard ? experimentsCard.actionText : runsCard.actionText
    // The window's keys, to name them in `keys`.
    property var windowActions
    readonly property AppActions keys: AppActions {
        objectName: "overviewActions"
        inherit: root.windowActions
        set: "all" // lint-ok: a name, not shown
        sets: ({
            "all": [ // lint-ok: a name, not shown
                { ids: ["back"], label: qsTr("projects") },
                ...(root.cardFocused ? [
                    { keys: [KeyLabels.enter], label: root.cardActionText, by: "the cards" } // lint-ok: a name, not shown
                ] : []),
                { ids: ["section-1", "section-2", "section-3"], label: qsTr("sections") }, // lint-ok: keys and ids, not shown: section-1, section-2, section-3
                ...(root.cardFocused ? [
                    { keys: root.stacked ? KeyLabels.vertical : [KeyLabels.arrows[0], KeyLabels.arrows[1]], label: qsTr("cards"), by: "the cards" } // lint-ok: keys and ids, not shown: the cards
                ] : [])
            ]
        })
    }

    signal enterSidebar
    // A section is wanted: "instruments", "experiments" or "runs".
    signal goTo(string section)
    // The last experiment is to run again: its page opens with Start in focus.
    signal runAgainAsked(string ref)
    // The run going is to be shown (its page).
    signal showRunAsked

    function within(ancestor, item) {
        for (let found = item; found; found = found.parent) {
            if (found === ancestor)
                return true
        }
        return false
    }

    // The main action of the header, and of the card of the next step: see `step`.
    function mainAction() {
        if (pageInfo.step === "run")
            root.runAgainAsked(pageInfo.offer.ref)
        else if (pageInfo.step === "show")
            root.showRunAsked()
        else
            root.goTo(pageInfo.step === "instruments" ? "instruments" : "experiments") // lint-ok: codes, not shown
    }

    // Enter on a card: the first action it names.
    function cardAction(card) {
        if (card === instrumentsCard) {
            if (instrumentsCard.zeroButton.visible && instrumentsCard.zeroButton.enabled)
                Instruments.zero()
            else
                root.goTo("instruments") // lint-ok: code, not shown
        } else if (card === experimentsCard) {
            if (experimentsCard.runAgainButton.visible)
                root.runAgainAsked(pageInfo.offer.ref)
            else
                root.goTo("experiments") // lint-ok: code, not shown
        } else if (runsCard.showButton.visible) {
            root.showRunAsked()
        } else {
            root.goTo("runs") // lint-ok: code, not shown
        }
    }

    // The arrows between cards: left and right side by side, up and down stacked; left of the first goes to the side bar.
    function arrow(card, key) {
        const at = root.cards.indexOf(card)
        const by = root.stacked ? (key === Qt.Key_Down ? 1 : key === Qt.Key_Up ? -1 : 0)
            : (key === Qt.Key_Right ? 1 : key === Qt.Key_Left ? -1 : 0)
        if (by === 0)
            return
        if (at + by < 0) {
            if (!root.stacked)
                root.enterSidebar()
            return
        }
        const target = root.cards[at + by]
        if (target) {
            target.forceActiveFocus(Qt.TabFocusReason)
            root.reveal(target)
        }
    }

    // Where Tab (by 1) and Shift+Tab (by -1) go from a stop: the next stop, past the ends `nextItem` and `prevItem`.
    function neighbour(item, by) {
        const at = root.stops.indexOf(item)
        return root.stops[at + by] ?? (by > 0 ? root.nextItem : root.prevItem)
    }

    // Scroll the page so `item` is in view.
    function reveal(item) {
        if (!item || !root.within(scroller.contentItem, item))
            return
        const top = item.mapToItem(scroller.contentItem, 0, 0).y
        const bottom = top + item.height
        if (top < scroller.contentY)
            scroller.contentY = Math.max(0, top - Theme.space3)
        else if (bottom > scroller.contentY + scroller.height)
            scroller.contentY = Math.min(Math.max(0, scroller.contentHeight - scroller.height), bottom + Theme.space3 - scroller.height)
    }

    // The card the next step belongs to takes the focus (Enter there does the step).
    function focusMain(reason) {
        root.nextCard.forceActiveFocus(reason ?? Qt.TabFocusReason)
        return true
    }

    // The page follows the focus.
    onFocusedChanged: root.reveal(root.focused)

    // ... and the cards growing under it (their content arrives after the page opens).
    Connections {
        target: scroller
        function onContentHeightChanged() {
            root.reveal(root.focused)
        }
    }

    AppColumn {
        id: columnFrame
    }

    // The column's width and place come from `columnFrame`: a share of the area right of the side bar.
    ColumnLayout {
        id: column
        spacing: 0
        x: columnFrame.columnX
        y: Theme.contentPadding
        width: columnFrame.columnWidth
        height: root.height - Theme.contentPadding

        AppContentHeader {
            id: header
            objectName: "overviewHeader"
            prevItem: root.prevItem
            nextItem: mainButton
            initials: Users.users.find(user => user.folder === Shell.user)?.initials ?? ""
            crumbs: [Shell.userName]
            linkedCrumbs: [0]
            onCrumbPicked: Instruments.leave()
            title: Shell.project
            subtitle: OverviewWords.subtitle(Runs.runCount, Runs.latest.length > 0 ? Format.day(Runs.latest[0].when, true, Language.language) : "")
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space5

            AppButton {
                id: mainButton
                KeyNavigation.tab: root.neighbour(mainButton, 1)
                KeyNavigation.backtab: root.neighbour(mainButton, -1)
                objectName: "overviewMain"
                text: OverviewWords.nextText(pageInfo.step, pageInfo.offer?.name ?? "")
                variant: "accent"
                large: true
                keys: [KeyLabels.enter]
                onClicked: root.mainAction()
            }
        }

        AppScroller {
            id: scroller
            objectName: "overviewScroller"
            contentHeight: grid.implicitHeight + Theme.space5
            Layout.fillWidth: true
            Layout.fillHeight: true

            GridLayout {
                id: grid
                objectName: "overviewCards"
                width: scroller.width
                columns: root.stacked ? 1 : 5
                columnSpacing: 0
                rowSpacing: root.stacked ? 0 : Theme.space1

                OverviewInstrumentsCard {
                    id: instrumentsCard
                    info: pageInfo
                    neighbour: root.neighbour
                    stacked: root.stacked
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.preferredWidth: 100
                    Layout.minimumHeight: root.stacked ? 0 : Theme.instrumentCardHeight * 2
                    onActivated: root.cardAction(instrumentsCard)
                    onArrowPressed: key => root.arrow(instrumentsCard, key)
                    onGoTo: section => root.goTo(section)
                }

                Icon {
                    objectName: "overviewArrow"
                    name: root.stacked ? "arrow-down" : "arrow-right"
                    size: Theme.iconMedium
                    color: Theme.dividerStrong
                    Layout.alignment: Qt.AlignCenter
                    Layout.preferredWidth: root.stacked ? Theme.iconMedium : Theme.space5 + Theme.space1
                    Layout.preferredHeight: root.stacked ? Theme.space5 : Theme.iconMedium
                }

                OverviewExperimentsCard {
                    id: experimentsCard
                    info: pageInfo
                    neighbour: root.neighbour
                    stacked: root.stacked
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.preferredWidth: 100
                    Layout.minimumHeight: root.stacked ? 0 : Theme.instrumentCardHeight * 2
                    onActivated: root.cardAction(experimentsCard)
                    onArrowPressed: key => root.arrow(experimentsCard, key)
                    onGoTo: section => root.goTo(section)
                    onRunAgainAsked: ref => root.runAgainAsked(ref)
                }

                Icon {
                    objectName: "overviewArrow"
                    name: root.stacked ? "arrow-down" : "arrow-right"
                    size: Theme.iconMedium
                    color: Theme.dividerStrong
                    Layout.alignment: Qt.AlignCenter
                    Layout.preferredWidth: root.stacked ? Theme.iconMedium : Theme.space5 + Theme.space1
                    Layout.preferredHeight: root.stacked ? Theme.space5 : Theme.iconMedium
                }

                OverviewRunsCard {
                    id: runsCard
                    info: pageInfo
                    neighbour: root.neighbour
                    stacked: root.stacked
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.preferredWidth: 100
                    Layout.minimumHeight: root.stacked ? 0 : Theme.instrumentCardHeight * 2
                    onActivated: root.cardAction(runsCard)
                    onArrowPressed: key => root.arrow(runsCard, key)
                    onGoTo: section => root.goTo(section)
                    onShowRunAsked: root.showRunAsked()
                }

                // Under each card, side by side: the sentence Help says of it (stacked, the cards carry it).
                Repeater {
                    model: root.stacked ? [] : ["instruments", "", "experiment", "", "run"] // lint-ok: codes, not shown
                    AppLabel {
                        required property string modelData
                        objectName: modelData !== "" ? "overviewHelp" : ""
                        text: OverviewWords.fit(modelData)
                        wrap: true
                        role: "detail"
                        color: Theme.textMuted
                        Layout.fillWidth: modelData !== ""
                        Layout.preferredWidth: modelData !== "" ? 100 : 0
                        Layout.topMargin: Theme.space1
                    }
                }
            }
        }
    }
}
