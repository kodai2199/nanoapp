pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// One run opened, read-only, on the page of a run: what it was asked (parameters, name, sample, notes, instruments),
// how it ended (the result line, the plot) and what it said (the log). Reads `Runs`; the cards take plain properties
// (step 9 uses them on the page where a run is started). Notes are the one thing that can be written.
FocusScope {
    id: root
    objectName: "runView"

    readonly property var run: Runs.opened
    readonly property bool failed: run.outcome === "failed"
    readonly property bool notSafe: (run.tags ?? []).includes("not-safe")
    // Notes were saved: said quietly until they change again.
    property bool saved: false
    property Item prevItem
    property Item nextItem
    readonly property Item firstItem: header.firstLink ?? backButton
    readonly property Item lastItem: logCard.lastItem
    readonly property string when: Format.longWhen(root.run.when ?? "", Language.language)
    // What the run's name says that its title does not: an analysis result's name starts with its
    // analysis (the title), so only the rest ("2 runs") is new; a name equal to the title says nothing.
    readonly property string nameBeyondTitle: {
        const name = root.run.name ?? "", title = root.run.title ?? ""
        if (name === title)
            return ""
        return title !== "" && name.startsWith(title + " · ") ? name.slice(title.length + 3) : name
    }
    // A run of another project (opened from the list of all projects): its crumbs name the project, and its parameters
    // go into this project's form only when this project offers its experiment.
    readonly property string crumbName: (root.run.name ?? "") !== "" ? root.run.name : (root.run.title ?? "")
    readonly property bool elsewhere: root.run.here === false
    // an analysis result is used on the runs it read: off when one is gone
    readonly property bool analysis: root.run.kind === "analysis"
    readonly property bool inputsGone: root.analysis && ((root.run.inputs ?? []).length === 0 || (root.run.inputs ?? []).some(item => item.state !== "found"))
    readonly property bool useOff: root.analysis ? root.inputsGone : root.elsewhere && root.offer === null
    // A run that is going is not changed (the bridge says so as well).
    readonly property bool going: root.run.outcome === "running"
    readonly property bool overlayOpen: exportMenu.opened
    readonly property alias body: body
    readonly property alias header: header
    readonly property alias backButton: backButton
    readonly property alias parametersCard: parametersCard
    readonly property alias sourceCard: sourceCard
    readonly property alias analysesCard: analysesCard
    readonly property alias instrumentsCard: sourceCard.instruments
    readonly property alias inputsCard: sourceCard.inputsCard
    readonly property alias runNotSafe: notSafeBanner
    readonly property alias outcomeTag: outcomeTag
    readonly property alias tagList: tagList
    readonly property alias useReason: useReason
    readonly property alias useButton: useButton
    readonly property alias exportButton: exportButton
    readonly property alias showButton: showButton
    readonly property alias analyseButton: analyseButton
    readonly property alias editButton: editButton
    readonly property alias moveButton: moveButton
    readonly property alias trashButton: trashButton
    readonly property alias runExportMenu: exportMenu
    readonly property alias runResult: plotCard.runResult
    readonly property alias runPlot: plotCard.runPlot
    readonly property alias plotChooser: plotCard.plotChooser
    readonly property alias logSwitch: plotCard.logSwitch
    readonly property alias detailsButton: plotCard.detailsButton
    readonly property alias copyDetailsButton: plotCard.copyDetailsButton
    readonly property alias detailsBlock: plotCard.detailsBlock
    readonly property alias runLog: logCard.view
    readonly property alias details: detailsCard
    readonly property alias plotCard: plotCard
    readonly property alias logCard: logCard
    readonly property Item focused: Window.window ? Window.window.activeFocusItem : null
    readonly property int pad: Theme.space2
    // the parameters take a third of the width, never less than a card: the plot gets the rest
    readonly property real leftWidth: Math.max(Theme.cardMinWidth, Math.round((column.width - Theme.gridGap) / 3))
    signal back
    signal enterSidebar
    signal exportRequested(string kind)
    signal copied(string text)
    signal editRequested
    signal moveRequested
    signal analyseRequested
    signal trashRequested

    function focusMain(reason) {
        useButton.forceActiveFocus(reason ?? Qt.TabFocusReason)
        return true
    }

    // The notes of the run that are not on the disk yet (undefined: none).
    readonly property var heldNotes: Runs.heldNotes[root.run.folder ?? ""]
    // The notes field keeps what was typed when it is left; the page closing says so first.
    function commit(leaving) {
        detailsCard.commit(leaving)
    }
    function openLinked(folder) {
        root.commit(true)
        Runs.openLinked(folder)
    }

    // The body shows the focused control: the page scrolls to it.
    function reveal(item) {
        if (!item || !Tree.holds(column, item))
            return
        const top = item.mapToItem(column, 0, 0).y + column.y
        const bottom = top + item.height
        if (top - Theme.space3 < body.contentY)
            body.contentY = Math.max(0, top - Theme.space3)
        else if (bottom + Theme.space3 > body.contentY + body.height)
            body.contentY = Math.min(Math.max(0, body.contentHeight - body.height), bottom + Theme.space3 - body.height)
    }

    // The experiment of the run, when it is still found: its declared labels name the parameters.
    readonly property var offer: Experiments.offers.find(item => item.ref === (root.run.ref ?? "")) ?? null
    readonly property var parameters: (root.run.parameters ?? []).map(item => Object.assign({}, item,
        { label: root.offer?.parameters.find(declared => declared.name === item.name)?.label ?? item.label ?? item.name }))
    // The roles with their limits worded as the instruments words them (never the record's keys).
    readonly property var roles: (root.run.roles ?? []).map(item => Object.assign({}, item, { role: InstrumentsWords.roleNameOf([], item.role), limits: InstrumentsWords.limitsLine(item.limitItems ?? []) }))
    // What the result line says: how it ended, and the points, the time and whether it was safe.
    // Why it failed, in the app's language (the problem the bridge said), else as the record says it.
    readonly property string reason: Messages.said(run.reason, run.error)
    // The text behind "Details": the reason first, then where it came from and the last log lines. A record with a
    // code leaves its sentence out of `errorDetail` (the reason above is that sentence, worded); one without opens
    // with it already.
    readonly property string detailsText: Messages.has(run.reason)
        ? [root.reason, root.run.errorDetail ?? ""].filter(part => part !== "").join("\n")
        : (root.run.errorDetail ?? "")
    // An analysis that raised says it as the plugin's own text, quoted apart (the core's own reasons stay as the record says them).
    readonly property string resultText: failed ? (root.analysis && root.run.errorByPlugin === true ? AnalyseWords.failure(run.error ?? "") : qsTr("Failed: %1").arg(root.reason)) : RunWords.outcomeText(run.outcome)
    readonly property string resultDetail: {
        const parts = [RunWords.pointsText(run.points ?? 0)]
        if ((run.duration ?? "") !== "")
            parts.push(run.duration)
        parts.push(RunWords.safeText(run.safe ?? null))
        return parts.join(" · ")
    }

    onFocusedChanged: root.reveal(root.focused)
    Connections {
        target: Runs
        function onOpenedChanged() { root.saved = false }
        function onDone(action, folder) { if (action === "setNotes" && folder === root.run.folder) root.saved = true }
    }
    // The keys of the open run are the screen's (`RunsScreen` declares them); these are what they ask for.
    readonly property bool hasFocus: root.focused !== null && Tree.holds(root, root.focused)
    function openExport() {
        exportMenu.openAt(exportButton, Qt.point(0, exportButton.height))
    }
    function choosePlot(index) {
        plotCard.choose(index)
    }
    Keys.onTabPressed: event => {
        const next = root.focused ? root.focused.nextItemInFocusChain(true) : null
        if (root.nextItem && next && !Tree.holds(root, next)) {
            root.nextItem.forceActiveFocus(Qt.TabFocusReason)
            event.accepted = true
        }
    }
    Keys.onBacktabPressed: event => {
        const before = root.focused ? root.focused.nextItemInFocusChain(false) : null
        if (root.prevItem && before && !Tree.holds(root, before)) {
            root.prevItem.forceActiveFocus(Qt.TabFocusReason)
            event.accepted = true
        }
    }

    TextEdit {
        id: clipboard
        visible: false
        font.family: Theme.fontFamily
    }
    function copyText(text) {
        clipboard.text = text
        clipboard.selectAll()
        clipboard.copy()
        root.copied(text)
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        AppBanner {
            id: notSafeBanner
            objectName: "runNotSafe"
            visible: root.notSafe
            text: (root.run.notSafe ?? []).length > 0 ? qsTr("NOT safe · %1").arg(root.run.notSafe.map((text, i) => Messages.said(root.run.notSafeWhy?.[i], text)).join("; ")) : qsTr("NOT safe")
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space4
        }
        AppContentHeader {
            id: header
            objectName: "runHeader"
            prevItem: root.prevItem
            nextItem: backButton
            linkedCrumbs: [0]
            onCrumbPicked: root.back()
            crumbs: root.elsewhere ? [qsTr("Runs"), root.run.project ?? "", root.crumbName] : [qsTr("Runs"), root.crumbName]
            title: root.run.title ?? ""
            subtitleTail: root.when
            subtitle: root.nameBeyondTitle === "" ? root.when
                : root.nameBeyondTitle !== (root.run.name ?? "") ? root.nameBeyondTitle + " · " + root.when
                : qsTr("Run %1 · %2").arg(root.nameBeyondTitle).arg(root.when)
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space5
            detail: Flow {
                spacing: Theme.space2
                width: parent ? parent.width : 0

                AppTag {
                    id: outcomeTag
                    objectName: "outcomeTag"
                    text: RunWords.outcomeText(root.run.outcome ?? "")
                    tone: RunWords.outcomeTone(root.run.outcome ?? "")
                }
                Repeater {
                    id: tagList
                    model: RunWords.tags(root.run.tags ? root.run : { tags: [], outcome: "" }, Run.view.state)

                    AppTag {
                        required property var modelData

                        objectName: "runTag"
                        text: modelData.text
                        tone: modelData.tone
                        }
                        }
                        AppLabel {
                            id: useReason
                            objectName: "useReason"
                            visible: root.useOff
                            text: root.analysis ? qsTr("A run it read is gone") : qsTr("Not in this project")
                            role: "detail"
                        }
                        AppLabel {
                            objectName: "tidyReason"
                            visible: root.going
                            text: qsTr("A run is going")
                            role: "detail"
                        }
            }

            AppButton {
                id: backButton
                objectName: "backButton"
                text: qsTr("All runs")
                iconName: "arrow-left"
                large: true
                keys: [KeyLabels.esc]
                KeyNavigation.backtab: header.lastLink ?? root.prevItem
                onClicked: root.back()
            }
            AppButton {
                id: useButton
                objectName: "useButton"
                text: qsTr("Use these parameters")
                variant: "accent"
                large: true
                enabled: !root.useOff
                onClicked: Runs.useParameters(root.run.folder)
            }
        }
        AppScroller {
            id: body
            objectName: "runBody"
            contentHeight: column.height + column.y * 2
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: -root.pad
            Layout.rightMargin: -root.pad

            RowLayout {
                id: column
                x: root.pad
                y: root.pad
                width: body.width - root.pad * 2
                spacing: Theme.gridGap

                ColumnLayout {
                    spacing: Theme.gridGap
                    Layout.fillWidth: true
                    Layout.preferredWidth: root.leftWidth
                    Layout.minimumWidth: 0
                    Layout.alignment: Qt.AlignTop

                    RunParametersCard {
            id: parametersCard
                        visible: root.parameters.length > 0 // an analysis without parameters has no card
                        cornerText: qsTr("as they ran")
                        parameters: root.parameters
                        headings: root.run.headings ?? []
                    }
                    RunDetailsCard {
                        id: detailsCard
                        name: root.run.name ?? ""
                        sample: root.run.sample ?? ""
                        runKey: root.run.folder ? root.run.visit + "\n" + root.run.folder : ""
                        notes: root.heldNotes?.text ?? root.run.notes ?? ""
                        unsaved: root.heldNotes?.refused ?? false
                        folderName: root.run.folderName ?? ""
                        saved: root.saved
                        onNotesCommitted: (folder, text, over) => Runs.setNotes(folder, text, over)
                    }
                    RunSourceCard {
            id: sourceCard
                        kind: root.run.kind ?? ""
                        roles: root.roles
                        inputs: root.run.inputs ?? []
                        onInputOpened: folder => root.openLinked(folder)
                    }
                    RunAnalysesCard {
            id: analysesCard
                        analyses: root.run.analyses ?? []
                        onOpenRequested: folder => root.openLinked(folder)
                    }
                }
                ColumnLayout {
                    spacing: Theme.gridGap
                    Layout.fillWidth: true
                    Layout.preferredWidth: column.width - Theme.gridGap - root.leftWidth
                    Layout.minimumWidth: 0
                    Layout.alignment: Qt.AlignTop

                    RunPlotCard {
                        id: plotCard
                        // the window's share, but never less than what the card's own lines (a failure's details) need
                        Layout.preferredHeight: Math.max(plotCard.implicitHeight, Theme.plotCardHeight(root.Window.window ? root.Window.window.height : root.height, body.height, column.y * 2))
                        plots: Runs.plots
                        resultTone: root.notSafe ? "notsafe" : RunWords.resultTone(root.run.outcome ?? "")  // lint-ok: a code or a format, not shown
                        resultText: root.resultText
                        resultDetail: root.resultDetail
                        details: root.failed ? root.detailsText : ""
                        onCopyDetails: root.copyText(root.detailsText)

                        AppButton {
                            id: exportButton
                            objectName: "exportButton"
                            text: qsTr("Export…")
                            iconName: "external-link"
                            small: true
                            keys: [KeyLabels.ctrlE]
                            onClicked: exportMenu.openAt(exportButton, Qt.point(0, exportButton.height))
                        }
                        AppButton {
                            id: showButton
                            objectName: "showButton"
                            text: qsTr("Show in the file manager")
                            iconName: "folder"
                            small: true
                            onClicked: Runs.show("")
                            }
                            AppButton {
                                id: analyseButton
                                objectName: "analyseButton"
                                text: qsTr("Analyse…")
                                iconName: "chart-line"
                                small: true
                                enabled: !root.going
                                keys: [KeyLabels.shiftA]
                                onClicked: root.analyseRequested()
                            }
                            AppButton {
                                id: editButton
                                objectName: "editButton"
                                text: qsTr("Edit details…")
                                iconName: "pencil"
                                small: true
                                enabled: !root.going
                                keys: [KeyLabels.f2]
                                onClicked: root.editRequested()
                            }
                            AppButton {
                                id: moveButton
                                objectName: "moveButton"
                                text: qsTr("Move to project…")
                                iconName: "folder"
                                small: true
                                enabled: !root.going
                                onClicked: root.moveRequested()
                            }
                            AppButton {
                                id: trashButton
                                objectName: "trashButton"
                                text: qsTr("Move to the trash")
                                iconName: "trash-2"
                                small: true
                                enabled: !root.going
                                onClicked: root.trashRequested()
                            }
                    }
                    RunLogCard {
                        id: logCard
                        tabTarget: root.nextItem
                        lines: Runs.log.map(line => ({ time: Format.clock(line.time, Language.language), level: line.level, source: line.source, text: RunWords.logText(line.key, line.args, line.text, line.said) }))
                        onCopied: text => root.copyText(text)
                    }
                }
            }
        }
    }
    AppMenu {
        id: exportMenu
        objectName: "runExportMenu"
        items: [
            { id: "csv", text: qsTr("Export as CSV"), iconName: "external-link" },  // lint-ok: the id csv of a menu entry, not shown
            { id: "feather", text: qsTr("Export as Feather"), iconName: "external-link" },  // lint-ok: the id feather of a menu entry, not shown
            { id: "png", text: qsTr("Export as PNG"), iconName: "external-link" }  // lint-ok: the id png of a menu entry, not shown
        ]
        onTriggered: itemId => Runs.export(root.run.folder, itemId)
    }
}
