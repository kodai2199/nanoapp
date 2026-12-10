pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The project itself: where it opens. The header names it and says what to do next (the main button, Enter);
// under it stand three connected cards, Bench -> Experiments -> Runs. A new project shows them as a checklist:
// the step to do now is ringed, the others dimmed but usable, and each becomes its live card once done. Below
// `stackWidth` of content the cards stand over each other, the arrows point down and the page scrolls. The way
// back from every section ends here, and Esc here leaves the project.
FocusScope {
    id: root
    objectName: "overviewScreen"

    // Tab order across the frame: Tab goes on from the last stop, Shift+Tab to the first.
    property Item prevItem
    property Item nextItem
    readonly property bool overlayOpen: false
    readonly property Item firstItem: header.firstLink
    readonly property Item lastItem: root.stops.length > 0 ? root.stops[root.stops.length - 1] : header.firstLink

    // Content width below which the cards stack.
    readonly property int stackWidth: 760
    readonly property bool stacked: column.width < root.stackWidth

    // What the project has: a run (going, queued or saved) and an instrument on the bench. A card is live once
    // its step is done, else it is a step of the checklist.
    readonly property bool going: Run.busy || Queue.on
    // The experiment the run belongs to (the shown one when the run does not say).
    readonly property string runExperiment: Run.runExperiment !== "" ? Run.runExperiment : (Run.experiment.name ?? "")
    readonly property bool hasRuns: Runs.runCount > 0 || root.going
    readonly property bool benchLive: Bench.instruments.length > 0 || root.hasRuns
    // The step to do now: 1 (the bench) or 2 (an experiment); 0 once all is done.
    readonly property int stepNow: !root.benchLive ? 1 : !root.hasRuns ? 2 : 0
    readonly property var offer: Experiments.offers.find(item => item.ref === Experiments.lastUsed)
    readonly property bool canRun: root.offer !== undefined && root.offer.canStart
    // The next step, in a word: "show" (the run going), "run" (the last experiment again), "bench" (set it up) or
    // "experiment" (choose one).
    readonly property string step: root.going ? "show" : root.canRun ? "run" : !Bench.ready ? "bench" : "experiment" // lint-ok: codes, not shown
    // The card the next step belongs to.
    readonly property Item nextCard: root.step === "bench" ? benchCard : root.step === "show" ? runsCard : experimentsCard
    readonly property var benchLine: BenchWords.summary({
        opening: Bench.opening, inRun: Bench.lent, ready: Bench.ready,
        notSafe: Bench.active && !Bench.closing && !Bench.stuck && !Bench.zeroing ? Bench.notSafe : [],
        canZero: Bench.canZero && !Bench.zeroing, waiting: Bench.waiting, instruments: Bench.instruments,
        roles: Bench.roles, lists: Bench.lists
    })
    readonly property var cards: [benchCard, experimentsCard, runsCard]
    // Every stop of Tab, in order.
    readonly property var stops: [header.firstLink, mainButton, benchCard, benchZero, benchOpen, experimentsCard, runAgain, chooseExperiment, runsCard, showRun, openRuns]
        .filter(item => item && item.visible && item.enabled)
    readonly property Item focused: Window.window ? Window.window.activeFocusItem : null
    // The card the focus is in (null: elsewhere).
    readonly property Item cardFocused: root.cards.find(card => card.activeFocus || root.within(card, root.focused)) ?? null
    // What Enter does on each card, in words.
    readonly property string benchActionText: benchZero.visible ? benchZero.text : benchOpen.text
    readonly property string experimentsActionText: runAgain.visible ? runAgain.text : chooseExperiment.text
    readonly property string runsActionText: showRun.visible ? showRun.text : qsTr("Open runs")
    // What the status line says: Esc and the sections are the window's keys, the cards' arrows and Enter their own.
    readonly property var hints: keys.hints
    // What Enter does on the focused card, in words.
    readonly property string cardActionText: root.cardFocused === benchCard ? root.benchActionText
        : root.cardFocused === experimentsCard ? root.experimentsActionText : root.runsActionText
    // The window's keys, to name them in `keys`.
    property var windowActions
    AppActions {
        id: keys
        objectName: "overviewActions"
        inherit: root.windowActions
        set: "all" // lint-ok: a name, not shown
        sets: ({
            "all": [ // lint-ok: a name, not shown
                { ids: ["back"], label: qsTr("projects") },
                ...(root.cardFocused ? [
                    { keys: root.stacked ? KeyLabels.vertical : [KeyLabels.arrows[0], KeyLabels.arrows[1]], label: qsTr("cards"), by: "the cards" }, // lint-ok: keys and ids, not shown: the cards
                    { keys: [KeyLabels.enter], label: root.cardActionText, by: "the cards" } // lint-ok: a name, not shown
                ] : []),
                { ids: ["section-1", "section-2", "section-3"], label: qsTr("sections") } // lint-ok: keys and ids, not shown: section-1, section-2, section-3
            ]
        })
    }

    signal enterSidebar
    // A section is wanted: "bench", "experiments" or "runs".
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
        if (root.step === "run")
            root.runAgainAsked(root.offer.ref)
        else if (root.step === "show")
            root.showRunAsked()
        else
            root.goTo(root.step === "bench" ? "bench" : "experiments") // lint-ok: codes, not shown
    }

    // Enter on a card: the first action it names.
    function cardAction(card) {
        if (card === benchCard) {
            if (benchZero.visible && benchZero.enabled)
                Bench.zero()
            else
                root.goTo("bench") // lint-ok: code, not shown
        } else if (card === experimentsCard) {
            if (runAgain.visible)
                root.runAgainAsked(root.offer.ref)
            else
                root.goTo("experiments") // lint-ok: code, not shown
        } else if (showRun.visible) {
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

    // The column is at most `contentMaxWidth` wide and centred in the area right of the side bar.
    ColumnLayout {
        id: column
        spacing: 0
        x: Math.max(Theme.space6, (root.width - width) / 2)
        y: Theme.contentPadding
        width: Math.min(root.width - Theme.space6 * 2, Theme.contentMaxWidth)
        height: root.height - Theme.contentPadding

        AppContentHeader {
            id: header
            objectName: "overviewHeader"
            prevItem: root.prevItem
            nextItem: mainButton
            initials: Users.users.find(user => user.folder === Shell.user)?.initials ?? ""
            crumbs: [Shell.userName]
            linkedCrumbs: [0]
            onCrumbPicked: Bench.leave()
            title: Shell.project
            subtitle: OverviewWords.subtitle(Runs.runCount, Runs.latest.length > 0 ? Format.day(Runs.latest[0].when, true, Language.language) : "")
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space5

            AppButton {
                id: mainButton
                KeyNavigation.tab: root.neighbour(mainButton, 1)
                KeyNavigation.backtab: root.neighbour(mainButton, -1)
                objectName: "overviewMain"
                text: OverviewWords.nextText(root.step, root.offer?.name ?? "")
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

                OverviewCard {
                    id: benchCard
                    KeyNavigation.tab: root.neighbour(benchCard, 1)
                    KeyNavigation.backtab: root.neighbour(benchCard, -1)
                    objectName: "benchCard"
                    title: root.benchLive ? qsTr("Bench") : OverviewWords.stepTitle(1)
                    iconName: "cable"
                    number: root.benchLive ? 0 : 1
                    ringed: root.stepNow === 1
                    keyName: "1"
                    help: OverviewWords.fit("bench") // lint-ok: code, not shown
                    stacked: root.stacked
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.preferredWidth: 100
                    Layout.minimumHeight: root.stacked ? 0 : Theme.instrumentCardHeight * 2
                    onActivated: root.cardAction(benchCard)
                    onArrowPressed: key => root.arrow(benchCard, key)

                    AppLabel {
                        objectName: "benchStep"
                        visible: !root.benchLive
                        text: OverviewWords.stepText(1)
                        wrap: true
                        Layout.fillWidth: true
                    }
                    AppStateDot {
                        objectName: "benchState"
                        status: root.benchLive ? root.benchLine.tone : "warn"
                        text: root.benchLive ? root.benchLine.text : OverviewWords.noInstruments()
                        Layout.fillWidth: true
                    }
                    Repeater {
                        model: root.benchLive ? Bench.instruments : []
                        RowLayout {
                            id: instrument
                            required property var modelData
                            objectName: "benchInstrument"
                            spacing: Theme.space2
                            Layout.fillWidth: true
                            AppLabel {
                                text: instrument.modelData.name
                                role: "strong"
                            }
                            AppLabel {
                                text: qsTr("%1 · %2").arg(BenchWords.instrumentDescription(instrument.modelData)).arg(BenchWords.instrumentStatus(instrument.modelData, Bench.now()))
                                role: "detail"
                                elide: Text.ElideRight
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                            }
                        }
                    }
                    AppLabel {
                        visible: root.benchLive && Bench.roles.length > 0
                        text: BenchWords.stepTitle("roles") // lint-ok: code, not shown
                        role: "caps"
                        color: Theme.textMuted
                        Layout.topMargin: Theme.space1
                    }
                    Repeater {
                        model: root.benchLive ? Bench.roles : []
                        RowLayout {
                            id: roleRow
                            required property var modelData
                            objectName: "benchRole"
                            spacing: Theme.space2
                            Layout.fillWidth: true
                            AppLabel {
                                text: BenchWords.roleName(roleRow.modelData)
                                role: "strong"
                            }
                            AppLabel {
                                text: BenchWords.roleLine(roleRow.modelData)
                                role: "detail"
                                elide: Text.ElideRight
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                            }
                        }
                    }
                    footer: [
                        AppButton {
                            id: benchZero
                            KeyNavigation.tab: root.neighbour(benchZero, 1)
                            KeyNavigation.backtab: root.neighbour(benchZero, -1)
                            objectName: "benchZero"
                            visible: root.benchLive && root.benchLine.action === "zero"
                            text: ExperimentWords.actionText("zero") // lint-ok: code, not shown
                            small: true
                            variant: "accent"
                            onClicked: Bench.zero()
                        },
                        AppButton {
                            id: benchOpen
                            KeyNavigation.tab: root.neighbour(benchOpen, 1)
                            KeyNavigation.backtab: root.neighbour(benchOpen, -1)
                            objectName: "benchOpen"
                            text: qsTr("Open bench")
                            small: true
                            variant: (root.step === "bench" || !root.benchLive) && !benchZero.visible ? "accent" : "plain"
                            keys: variant === "accent" ? [KeyLabels.enter] : []
                            onClicked: root.goTo("bench") // lint-ok: code, not shown
                        }
                    ]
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

                OverviewCard {
                    id: experimentsCard
                    KeyNavigation.tab: root.neighbour(experimentsCard, 1)
                    KeyNavigation.backtab: root.neighbour(experimentsCard, -1)
                    objectName: "experimentsCard"
                    title: root.hasRuns ? qsTr("Experiments") : OverviewWords.stepTitle(2)
                    iconName: "flask-conical"
                    number: root.hasRuns ? 0 : 2
                    ringed: root.stepNow === 2
                    dimmed: root.stepNow === 1
                    keyName: "2"
                    help: OverviewWords.fit("experiment") // lint-ok: code, not shown
                    stacked: root.stacked
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.preferredWidth: 100
                    Layout.minimumHeight: root.stacked ? 0 : Theme.instrumentCardHeight * 2
                    onActivated: root.cardAction(experimentsCard)
                    onArrowPressed: key => root.arrow(experimentsCard, key)

                    AppLabel {
                        objectName: "experimentsStep"
                        visible: !root.hasRuns
                        text: OverviewWords.stepText(2)
                        wrap: true
                        Layout.fillWidth: true
                    }
                    AppLabel {
                        visible: root.hasRuns && root.offer !== undefined
                        text: ExperimentWords.lastRun()
                        role: "caps"
                        color: Theme.textMuted
                    }
                    AppLabel {
                        objectName: "experimentName"
                        visible: root.hasRuns && root.offer !== undefined
                        text: root.offer?.name ?? ""
                        role: "name"
                        elide: Text.ElideRight
                        Layout.fillWidth: true
                    }
                    AppStateDot {
                        id: experimentState
                        objectName: "experimentState"
                        readonly property var line: root.offer !== undefined ? ExperimentWords.status(root.offer, Date.now() / 1000, ExperimentWords.finished(Run.busy, Run.state)) : ({ tone: "idle", text: "" })
                        visible: root.hasRuns && root.offer !== undefined
                        status: experimentState.line.tone
                        text: experimentState.line.text
                        Layout.fillWidth: true
                    }
                    Flow {
                        objectName: "experimentChips"
                        visible: root.hasRuns && root.offer !== undefined
                        spacing: Theme.space2 - Theme.space1 / 2
                        Layout.fillWidth: true
                        Repeater {
                            model: {
                                const last = Experiments.lastParameters
                                const parts = RunWords.parameterParts(last.values, Experiments.offers, root.offer?.name ?? "")
                                if ((last.sample ?? "") !== "")
                                    parts.push(qsTr("sample %1").arg(last.sample))
                                return parts
                            }
                            Rectangle {
                                id: chip
                                required property string modelData
                                objectName: "experimentChip"
                                implicitWidth: Math.min(chipText.implicitWidth + Theme.space2 * 2, grid.width)
                                implicitHeight: chipText.implicitHeight + Theme.space1
                                radius: Theme.radiusSmall
                                color: Theme.surfaceSunken
                                border.width: Theme.borderWidth
                                border.color: Theme.divider
                                AppLabel {
                                    id: chipText
                                    anchors.centerIn: parent
                                    width: parent.width - Theme.space2
                                    text: chip.modelData
                                    role: "detail"
                                    color: Theme.textSecondary
                                    elide: Text.ElideRight
                                }
                            }
                        }
                    }
                    AppLabel {
                        objectName: "experimentsCount"
                        text: ExperimentWords.count(Experiments.offers)
                        role: "detail"
                        color: Theme.textMuted
                        wrap: true
                        Layout.fillWidth: true
                    }
                    footer: [
                        AppButton {
                            id: runAgain
                            KeyNavigation.tab: root.neighbour(runAgain, 1)
                            KeyNavigation.backtab: root.neighbour(runAgain, -1)
                            objectName: "runAgain"
                            visible: root.hasRuns && root.canRun
                            text: qsTr("Use these parameters")
                            small: true
                            variant: "accent"
                            keys: root.step === "run" ? [KeyLabels.enter] : []
                            onClicked: root.runAgainAsked(root.offer.ref)
                        },
                        AppButton {
                            id: chooseExperiment
                            KeyNavigation.tab: root.neighbour(chooseExperiment, 1)
                            KeyNavigation.backtab: root.neighbour(chooseExperiment, -1)
                            objectName: "chooseExperiment"
                            text: qsTr("Choose experiment")
                            small: true
                            variant: !runAgain.visible && (root.step === "experiment" || !root.hasRuns) ? "accent" : "plain"
                            keys: variant === "accent" && root.step === "experiment" ? [KeyLabels.enter] : []
                            onClicked: root.goTo("experiments") // lint-ok: code, not shown
                        }
                    ]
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

                OverviewCard {
                    id: runsCard
                    KeyNavigation.tab: root.neighbour(runsCard, 1)
                    KeyNavigation.backtab: root.neighbour(runsCard, -1)
                    objectName: "runsCard"
                    title: root.hasRuns ? qsTr("Runs") : OverviewWords.stepTitle(3)
                    iconName: "list"
                    number: root.hasRuns ? 0 : 3
                    dimmed: root.stepNow !== 0
                    keyName: "3"
                    help: OverviewWords.fit("run") // lint-ok: code, not shown
                    stacked: root.stacked
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.preferredWidth: 100
                    Layout.minimumHeight: root.stacked ? 0 : Theme.instrumentCardHeight * 2
                    onActivated: root.cardAction(runsCard)
                    onArrowPressed: key => root.arrow(runsCard, key)

                    AppLabel {
                        objectName: "runsStep"
                        visible: !root.hasRuns
                        text: OverviewWords.stepText(3)
                        wrap: true
                        Layout.fillWidth: true
                    }
                    Rectangle {
                        objectName: "runsPlaceholder"
                        visible: !root.hasRuns
                        color: Theme.clear
                        radius: Theme.radiusMedium
                        border.width: Theme.borderWidth
                        border.color: Theme.dividerStrong
                        implicitHeight: bars.implicitHeight + Theme.space3 * 2
                        Layout.fillWidth: true
                        Column {
                            id: bars
                            anchors.fill: parent
                            anchors.margins: Theme.space3
                            spacing: Theme.space2 - Theme.space1 / 2
                            Repeater {
                                model: [0.8, 0.6, 0.7]
                                Rectangle {
                                    required property real modelData
                                    width: bars.width * modelData
                                    height: Theme.space2
                                    radius: Theme.space1 / 2
                                    color: Theme.surfaceSunken
                                }
                            }
                        }
                    }
                    AppStateDot {
                        id: runsStateDot
                        objectName: "runsState"
                        visible: root.hasRuns
                        status: root.going ? "accent" : "idle"
                        text: OverviewWords.runLine(Run.busy, Run.runName !== "" ? qsTr("%1 · %2").arg(Run.runName).arg(root.runExperiment) : root.runExperiment, Run.remaining, Queue.waiting, Run.state === "paused")
                        Layout.fillWidth: true
                    }
                    AppLabel {
                        visible: root.hasRuns && Runs.latest.length > 0
                        text: qsTr("Latest runs")
                        role: "caps"
                        color: Theme.textMuted
                        Layout.topMargin: Theme.space1
                    }
                    Repeater {
                        model: root.hasRuns ? Runs.latest : []
                        RowLayout {
                            id: runRow
                            required property var modelData
                            // what names the run: its name, else its sample, else its experiment (never an empty row)
                            readonly property string label: runRow.modelData.name || runRow.modelData.sample
                                || runRow.modelData.experiment || qsTr("Run")
                            objectName: "latestRun"
                            spacing: Theme.space2
                            Layout.fillWidth: true
                            // the card gives the width: the row's texts never widen it (no layout loop)
                            Layout.preferredWidth: 0
                            AppLabel {
                                text: runRow.label
                                role: "strong"
                                elide: Text.ElideRight
                                Layout.maximumWidth: Math.round(runsStateDot.width * 0.5)  // half the card, read off a sibling
                            }
                            AppLabel {
                                text: runRow.label === runRow.modelData.experiment ? "" : runRow.modelData.experiment
                                role: "detail"
                                elide: Text.ElideRight
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                            }
                            AppLabel {
                                text: Format.day(runRow.modelData.when, false, Language.language)
                                role: "detail"
                                color: Theme.textMuted
                            }
                        }
                    }
                    footer: [
                        AppButton {
                            id: showRun
                            KeyNavigation.tab: root.neighbour(showRun, 1)
                            KeyNavigation.backtab: root.neighbour(showRun, -1)
                            objectName: "showRun"
                            visible: root.going
                            text: qsTr("Show the run")
                            small: true
                            variant: "accent"
                            keys: root.step === "show" ? [KeyLabels.enter] : []
                            onClicked: root.showRunAsked()
                        },
                        AppButton {
                            id: openRuns
                            KeyNavigation.tab: root.neighbour(openRuns, 1)
                            KeyNavigation.backtab: root.neighbour(openRuns, -1)
                            objectName: "openRuns"
                            visible: root.hasRuns
                            text: qsTr("Open runs")
                            small: true
                            onClicked: root.goTo("runs") // lint-ok: code, not shown
                        }
                    ]
                }

                // Under each card, side by side: the sentence Help says of it (stacked, the cards carry it).
                Repeater {
                    model: root.stacked ? [] : ["bench", "", "experiment", "", "run"] // lint-ok: codes, not shown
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
