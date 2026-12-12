pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The form of one analysis on the chosen runs: a dropdown for each input column (pre-picked), the
// settings, and the sample fields (filled from what was remembered; one card per sample when the runs
// are of several). Start waits for what is needed; it runs `Analyses.start`, and the form stays until
// the analysis ends (Stop ends it early). The result is opened by the screen (`Analyses.finished`).
AppDialog {
    id: root


    // run folders analysed, the analysis' ref, and `Analyses.formFor` for them.
    property var runIds: []
    property string ref
    property var form: ({})
    // What the fields hold (text; a switch true or false; a sample field {sample: text} for several
    // samples), the column chosen for each input, and `Analyses.check` of both.
    property var values: ({})
    property var mapping: ({})
    property var checked: ({ ok: false, problems: ({}) })
    // What the last refusal or failure said, as data (null: nothing): the words are made of it in the language of the day.
    property var said: null
    readonly property string error: AnalyseWords.say(root.said)

    readonly property var columns: root.form.columns ?? []
    readonly property var samples: root.form.samples ?? []
    readonly property var parameters: root.form.parameters ?? []
    readonly property bool bySample: root.samples.length > 0
    // settings; and, when the runs have samples, the fields remembered per sample.
    readonly property var settings: root.parameters.filter(p => !(root.bySample && p.sample))
    readonly property var sampleFields: root.bySample ? root.parameters.filter(p => p.sample) : []
    readonly property bool several: root.samples.length > 1
    readonly property bool ready: root.ref !== "" && root.checked.ok === true && !Analyses.running
    readonly property var problems: root.sentences("")
    readonly property alias startButton: startButton
    readonly property alias card: settingsCard
    readonly property alias errorLine: errorLine
    readonly property alias pickers: pickers
    readonly property alias sampleCards: sampleCards

    // The form of `ref` on `folders`, its settings filled from `given` ({name: value}, an earlier
    // result's; the sample fields stay as remembered); false when it was refused (`error` says why).
    // `back` is the item that had focus before the sheet that chose this analysis.
    function show(ref: string, folders: var, back: var, keyboard: bool, given: var): bool {
        root.said = null
        const found = Analyses.formFor(ref, folders)
        if (found.ref === undefined)
            return false
        root.runIds = folders
        root.ref = found.ref
        root.form = found
        const filled = Object.assign({}, found.values)
        for (const field of found.parameters ?? []) {
            if (!field.sample && given && given[field.name] !== undefined && given[field.name] !== null)
                filled[field.name] = field.kind === "switch" ? given[field.name] === true : String(given[field.name])
        }
        root.values = filled
        const picked = {}
        for (const column of found.columns)
            picked[column.name] = column.pick ?? ""
        root.mapping = picked
        root.recheck()
        root.open()
        if (back) {
            root.previousFocus = back
            root.keyboard = keyboard
        }
        return true
    }

    function recheck(): void {
        root.checked = Analyses.check(root.ref, root.runIds, root.values, root.mapping)
    }

    // Sentences by field of what `check` found wrong: of `sample`'s fields, or (empty) of the others.
    function sentences(sample: string): var {
        const found = {}
        const wrong = root.checked.problems ?? ({})
        for (const key of Object.keys(wrong)) {
            const at = key.indexOf("@")
            if (key.startsWith("column@"))
                continue
            if (sample === "" && at < 0)
                found[key] = ExperimentWords.problem(wrong[key])
            else if (sample !== "" && at >= 0 && key.slice(at + 1) === sample)
                found[key.slice(0, at)] = ExperimentWords.problem(wrong[key])
        }
        return found
    }

    function columnProblem(name: string): string {
        const problem = (root.checked.problems ?? ({}))["column@" + name] // lint-ok: problem key, not shown
        return problem ? AnalyseWords.columnProblem(problem) : ""
    }

    // `sample`'s own values of the sample fields.
    function valuesOf(sample: string): var {
        const found = {}
        for (const field of root.sampleFields) {
            const held = root.values[field.name]
            found[field.name] = held !== null && typeof held === "object" ? (held[sample] ?? "") : held
        }
        return found
    }

    function setValue(name: string, value: var): void {
        const next = Object.assign({}, root.values)
        next[name] = value
        root.values = next
        root.recheck()
    }

    function setSampleValue(sample: string, name: string, text: string): void {
        const each = Object.assign({}, root.values[name])
        each[sample] = text
        root.setValue(name, each)
    }

    function setPick(name: string, column: string): void {
        const next = Object.assign({}, root.mapping)
        next[name] = column
        root.mapping = next
        root.recheck()
    }

    function go(): void {
        if (!root.ready)
            return
        root.said = null
        Analyses.start(root.ref, root.runIds, root.values, root.mapping)
    }

    // Defaults of the settings (not of the sample fields, those are what was remembered).
    function defaults(): void {
        const next = Object.assign({}, root.values)
        const fresh = Analyses.formFor(root.ref, root.runIds)
        for (const field of root.settings)
            next[field.name] = fresh.values[field.name]
        root.values = next
        root.recheck()
    }

    // The form's words again, from the same analysis in the language now chosen: what was typed and
    // picked stays (`values` and `mapping` are not touched). What was said stays too, as the same
    // cause: asking again is not a new refusal (a run gone since would say another cause).
    function relabel(): void {
        if (!root.opened || root.ref === "")
            return
        const kept = root.said
        const found = Analyses.formFor(root.ref, root.runIds)
        root.said = kept
        if (found.ref !== undefined)
            root.form = found
    }

    // Esc must not close the form while the analysis runs: Stop is only here
    closePolicy: Analyses.running ? Popup.NoAutoClose : Popup.CloseOnEscape
    title: root.form.name ?? ""
    width: parent ? Math.min(Theme.finderWidth + Theme.space7 * 4, parent.width - Theme.space6 * 2) : Theme.finderWidth
    bodyShare: 0.7

    Connections {
        target: Language
        function onLanguageChanged() { root.relabel() }
    }

    Connections {
        target: Analyses
        function onRefused(action, code, detail) {
            if (action === "formFor" || action === "check" || action === "start")
                root.said = { kind: "refusal", action: action, code: code, detail: detail }
        }
        function onFinished(folder, state, error) {
            if (!root.opened)
                return
            if (folder === "" && error !== "")
                root.said = { kind: "failure", error: error }
            else
                root.close()
        }
    }

    AppLabel {
        text: qsTr("%1 · %n run(s)", "", root.form.count ?? 0).arg(root.form.plugin ?? "")
        role: "detail"
        Layout.fillWidth: true
        Layout.minimumWidth: 0
    }

    AppCard {
        visible: root.columns.length > 0
        title: qsTr("Columns")
        spacing: Theme.space3

        Repeater {
            id: pickers
            model: root.columns

            ColumnLayout {
                id: pick
                required property var modelData
                readonly property string column: pick.modelData.name
                readonly property alias box: box
                readonly property alias problem: problem
                spacing: Theme.space1
                Layout.fillWidth: true
                Layout.minimumWidth: 0

                AppComboBox {
                    id: box
                    label: pick.modelData.unit !== "" ? pick.modelData.name + " (" + pick.modelData.unit + ")" : pick.modelData.name
                    model: (pick.modelData.optional ? [{ value: "", text: qsTr("None") }] : []).concat(pick.modelData.candidates.map(c => ({ value: c, text: c })))
                    currentValue: root.mapping[pick.modelData.name] ?? ""
                    onActivated: value => root.setPick(pick.modelData.name, value)
                    Layout.fillWidth: true
                }

                AppLabel {
                    id: problem
                    visible: text !== ""
                    text: root.columnProblem(pick.modelData.name)
                    role: "small"
                    color: Theme.danger
                    wrap: true
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                }
            }
        }
    }

    RunParametersCard {
        id: settingsCard
        visible: root.settings.length > 0
        title: qsTr("Settings")
        editable: true
        ref: root.ref
        parameters: root.settings
        groups: root.form.groups ?? []
        values: root.values
        problems: root.problems
        onValueEdited: (name, text) => root.setValue(name, text)
        onSwitchEdited: (name, on) => root.setValue(name, on)
        onDefaultsClicked: root.defaults()
    }

    Repeater {
        id: sampleCards
        model: root.sampleFields.length > 0 ? root.samples : []

        RunParametersCard {
            id: each
            required property string modelData
            title: root.several ? each.modelData : qsTr("Sample %1").arg(each.modelData)
            editable: true
            ref: root.ref
            parameters: root.sampleFields
            groups: root.form.groups ?? []
            values: root.several ? root.valuesOf(each.modelData) : root.values
            problems: root.sentences(root.several ? each.modelData : "")
            onValueEdited: (name, text) => root.several ? root.setSampleValue(each.modelData, name, text) : root.setValue(name, text)
        }
    }

    // what was said is brought into view when the form scrolls
    onSaidChanged: if (root.said !== null) Qt.callLater(() => root.reveal(errorLine))

    AppLabel {
        id: errorLine
        // the layout puts it in place after it appears: look again where it lands
        onYChanged: if (visible) Qt.callLater(() => root.reveal(errorLine))
        visible: root.error !== ""
        text: root.error
        role: "detail"
        color: Theme.danger
        wrap: true
        Layout.fillWidth: true
        Layout.minimumWidth: 0
    }

    buttons: [
        AppButton {
            objectName: "analyseFormCancel"
            text: qsTr("Cancel")
            enabled: !Analyses.running
            onClicked: root.close()
        },
        AppButton {
            objectName: "analyseFormStop"
            text: qsTr("Stop")
            visible: Analyses.running
            onClicked: Analyses.stop()
        },
        AppButton {
            id: startButton
            objectName: "analyseFormStart"
            text: Analyses.running ? qsTr("Analysing…") : qsTr("Start")
            variant: "accent"
            enabled: root.ready
            onClicked: root.go()
        }
    ]
}
