pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// An experiment's page, before a run: the form (one field per declared parameter, then Name, Sample and Notes),
// the plot's place, the instruments the experiment needs and Start with the one line that says why it is off.
// Reads `Run` (the form, what is wrong, why it cannot start) and `Bench` (the roles); typing goes to
// `Run.setValue` at once and fields never take their text from the list of declared parameters, so the caret
// stays where it is when `values` and `problems` come back. Esc (the frame) goes back to the list. Part C of
// step 9 drives the same page during and after a run.
FocusScope {
    id: root
    objectName: "experimentPage"

    readonly property var experiment: Run.experiment
    readonly property var parameters: root.experiment.parameters ?? []
    readonly property var blocker: Run.blocker
    readonly property bool blocked: root.blocker.code !== undefined
    readonly property var line: root.blocked ? ({ text: ExperimentWords.startLine(root.blocker, root.parameters),
        action: ExperimentWords.startAction(root.blocker) }) : ({ text: "", action: "" })
    readonly property var problemTexts: {
        const found = {}
        for (const name of Object.keys(Run.problems))
            found[name] = ExperimentWords.problem(Run.problems[name])
        return found
    }
    // The roles the experiment needs, as the instruments card shows them (kept while equal: a reading that
    // did not change never rebuilds the card, so a focused "Go to the bench" stays).
    property var roleRows: []
    property string message
    property Item prevItem
    property Item nextItem
    readonly property Item firstItem: backButton
    readonly property Item lastItem: plotCard.plotItem
    readonly property bool overlayOpen: false
    readonly property alias body: body
    readonly property alias fields: fieldsCard
    readonly property alias plotCard: plotCard
    readonly property Item focused: Window.window ? Window.window.activeFocusItem : null
    readonly property int pad: Theme.space2
    readonly property real leftWidth: Math.max(Theme.cardMinWidth, Math.round((column.width - Theme.gridGap) / 3))
    readonly property var hints: [{ keys: [KeyLabels.ctrlEnter], label: qsTr("start") },
        { keys: [KeyLabels.esc], label: qsTr("all experiments") },
        { keys: ["1", "2", "3"], label: qsTr("sections") }]

    signal back
    signal goTo(string section)
    signal enterSidebar

    function holds(ancestor, item) {
        for (let found = item; found; found = found.parent) {
            if (found === ancestor)
                return true
        }
        return false
    }

    function named(item, name) {
        if (item.objectName === name && item.visible)
            return item
        for (const child of item.children) {
            const found = root.named(child, name)
            if (found)
                return found
        }
        return null
    }

    // The first thing to type in; Start never takes the focus first (a held Enter must not start a run).
    function focusMain(reason) {
        const first = root.named(paramsCard, "parameterInput") // lint-ok: an item's name, not shown
            ?? root.named(fieldsCard, "runNameInput") // lint-ok: an item's name, not shown
        const target = first ?? backButton
        target.forceActiveFocus(reason ?? Qt.TabFocusReason)
        return true
    }

    // The notes are kept first, then the run starts (a refusal comes back through `Run.refused`).
    function start() {
        root.message = ""
        fieldsCard.commit()
        Run.start()
    }

    // The line's way out.
    function act(action) {
        if (action === "bench") {
            root.goTo("bench") // lint-ok: code, not shown
        } else if (action === "zero") {
            Bench.zero()
        } else if (action === "prepare") {
            Experiments.prepare(root.experiment.ref)
        } else if (action === "run") {
            const name = root.blocker.detail[0]
            Experiments.open(Experiments.offers.find(item => item.name === name)?.ref ?? root.experiment.ref)
        }
    }

    // One role of the bench, as a row of the instruments card.
    function roleRow(name) {
        const entry = Bench.roles.find(item => item.name === name)
        if (!entry || entry.channel === "")
            return { role: name, instrument: "", channel: "", limits: "", simulated: false, noLimits: false,
                readings: "", problem: entry && entry.missingCode !== "" ? BenchWords.missingText(entry) : qsTr("no channel chosen") }
        const choice = entry.choices.find(item => item.value === entry.channel)
        const limits = entry.limitsState === "set"
            ? entry.limits.filter(item => item.text !== "").map(item => qsTr("%1 %2").arg(BenchWords.limitLabel(item.name))
                .arg(item.unit !== "" ? item.text + " " + item.unit : item.text)).join(" · ") : ""
        return { role: name, instrument: choice ? choice.instrument : entry.channel.split(":")[0],
            channel: choice ? choice.channel : "", limits: limits, simulated: choice ? choice.simulated : false,
            noLimits: entry.accepted, problem: "",
            readings: entry.readings.map(item => qsTr("%1 %2").arg(item.name).arg(item.unit !== "" ? item.value + " " + item.unit : item.value)).join(" · ") }
    }

    function syncRoles() {
        const next = Run.usedRoles.map(name => root.roleRow(name))
        if (JSON.stringify(next) !== JSON.stringify(root.roleRows))
            root.roleRows = next
    }

    // body shows the focused control: the page scrolls to it.
    function reveal(item) {
        if (!item || !root.holds(column, item))
            return
        const top = item.mapToItem(column, 0, 0).y + column.y
        const bottom = top + item.height
        if (top - Theme.space3 < body.contentY)
            body.contentY = Math.max(0, top - Theme.space3)
        else if (bottom + Theme.space3 > body.contentY + body.height)
            body.contentY = Math.min(Math.max(0, body.contentHeight - body.height), bottom + Theme.space3 - body.height)
    }

    onFocusedChanged: root.reveal(root.focused)
    onVisibleChanged: if (visible) root.message = ""
    Component.onCompleted: root.syncRoles()

    Connections {
        target: Run
        function onRefused(action, code, detail) {
            root.message = ExperimentWords.pageRefusal(action, code, detail, root.parameters)
        }
        function onUsedRolesChanged() { root.syncRoles() }
    }
    Connections {
        target: Bench
        function onRolesChanged() { root.syncRoles() }
    }
    Connections {
        target: Language
        function onLanguageChanged() { root.syncRoles() }
    }

    Keys.onPressed: event => {
        if ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter) && (event.modifiers & Qt.ControlModifier)) {
            root.start()
            event.accepted = true
        }
    }
    Keys.onTabPressed: event => {
        const next = root.focused ? root.focused.nextItemInFocusChain(true) : null
        if (root.nextItem && next && !root.holds(root, next)) {
            root.nextItem.forceActiveFocus(Qt.TabFocusReason)
            event.accepted = true
        }
    }
    Keys.onBacktabPressed: event => {
        const before = root.focused ? root.focused.nextItemInFocusChain(false) : null
        if (root.prevItem && before && !root.holds(root, before)) {
            root.prevItem.forceActiveFocus(Qt.TabFocusReason)
            event.accepted = true
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        AppContentHeader {
            objectName: "experimentHeader"
            crumbs: [qsTr("Experiments"), root.experiment.name ?? ""]
            title: root.experiment.name ?? ""
            subtitle: qsTr("%1 · %2").arg(Shell.userName).arg(Shell.group.split("/").join(" / "))
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space5
            detail: Flow {
                spacing: Theme.space2
                width: parent ? parent.width : 0

                AppTag {
                    objectName: "stateTag"
                    text: qsTr("Ready to configure")
                    tone: "accent"
                }
            }

            RowLayout {
                spacing: Theme.space3
                Layout.alignment: Qt.AlignTop

                AppButton {
                    id: backButton
                    objectName: "backButton"
                    text: qsTr("All experiments")
                    iconName: "arrow-left"
                    large: true
                    keys: [KeyLabels.esc]
                    KeyNavigation.backtab: root.prevItem
                    onClicked: root.back()
                }
                ColumnLayout {
                    spacing: Theme.space2
                    Layout.alignment: Qt.AlignTop
                    Layout.maximumWidth: Math.round(root.width / 2)

                    AppButton {
                        id: startButton
                        objectName: "startButton"
                        text: qsTr("Start")
                        variant: "accent"
                        large: true
                        enabled: Run.canStart
                        keys: [KeyLabels.ctrlEnter]
                        Layout.alignment: Qt.AlignRight
                        onClicked: root.start()
                    }
                    RowLayout {
                        objectName: "startLineRow"
                        visible: root.blocked
                        spacing: Theme.space2
                        Layout.fillWidth: true

                        AppLabel {
                            objectName: "startLine"
                            text: root.line.text
                            color: Theme.danger
                            horizontalAlignment: Text.AlignRight
                            wrap: true
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                        }
                        AppButton {
                            id: lineAction
                            objectName: "startAction"
                            visible: root.line.action !== ""
                            text: ExperimentWords.actionText(root.line.action)
                            variant: "quiet"
                            small: true
                            onClicked: root.act(root.line.action)
                        }
                    }
                }
            }
        }
        AppMessage {
            objectName: "experimentMessage"
            visible: root.message !== ""
            tone: "error"
            text: root.message
            closeLabel: qsTr("Close")
            onClosed: root.message = ""
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space3
        }
        AppScroller {
            id: body
            objectName: "experimentBody"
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
                        id: paramsCard
                        editable: true
                        locked: Run.locked
                        parameters: root.parameters
                        values: Run.values
                        problems: root.problemTexts
                        onValueEdited: (name, text) => Run.setValue(name, text)
                        onSwitchEdited: (name, on) => Run.setValue(name, on)
                        onDefaultsClicked: Run.defaults()
                    }
                    RunFieldsCard {
                        id: fieldsCard
                        editable: true
                        locked: Run.locked
                        cornerText: qsTr("all optional")
                        name: Run.name
                        sample: Run.sample
                        notes: Run.notes
                        folderName: Run.folderName
                        onNameEdited: text => Run.setName(text)
                        onSampleEdited: text => Run.setSample(text)
                        onNotesCommitted: text => Run.setNotes(text)
                        onStartRequested: root.start()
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
                        idle: Run.plots.length === 0
                        idleText: qsTr("Not started")
                        emptyText: qsTr("The plot appears when the run starts")
                        plots: Run.plots.length > 0 ? Run.plots
                            : (root.experiment.plots ?? []).map(item => ({ title: qsTr("%1 against %2").arg(item.y).arg(item.x), feed: null, logY: false }))
                    }
                    RunInstrumentsCard {
                        id: instrumentsCard
                        roles: root.roleRows
                        onGoToBench: root.goTo("bench") // lint-ok: code, not shown
                    }
                }
            }
        }
    }
}
