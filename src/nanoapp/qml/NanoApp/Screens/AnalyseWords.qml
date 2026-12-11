pragma Singleton
import QtQuick
import NanoApp.Bridge

// The words of the Analyse sheet: what the Analyses bridge says in codes, as the words people read.
QtObject {
    id: root

    // Why an analysis does not fit the chosen runs (`Analyses.offer` item with `fits: false`).
    function lack(item) {
        const detail = item.detail ?? []
        switch (item.code) {
        case "few-runs":
            return qsTr("needs at least %n run(s)", "", Number(detail[0]))
        case "many-runs":
            return qsTr("takes at most %n run(s)", "", Number(detail[0]))
        case "column":
            return detail[1] !== "" ? qsTr("needs a column in %1 for “%2”").arg(String(detail[1])).arg(String(detail[0]))
                : qsTr("needs a column without unit for “%1”").arg(String(detail[0]))
        default:
            return qsTr("does not fit these runs")
        }
    }

    // The muted line under the list: how many analyses need what the runs lack.
    function lackingLine(count) {
        return qsTr("%n more need columns these runs lack", "", count)
    }

    // Why a slot of `Analyses` did nothing, as one sentence (the core's own sentence comes as `detail`).
    function refusal(action, code, detail) {
        const facts = root.factsOf(code, detail)
        const inner = code === "not-fit" && facts.code !== undefined ? facts.code : code
        switch (inner) {
        case "still-recording":
            return qsTr("“%1” is still being recorded; analyse it once it has finished.").arg(facts.run)
        case "no-runs":
            return qsTr("No run was given to analyse.")
        case "few-runs":
            return qsTr("“%1” needs at least %n run(s).", "", Number(facts.count)).arg(root.named(facts.name))
        case "many-runs":
            return qsTr("“%1” takes at most %n run(s).", "", Number(facts.count)).arg(root.named(facts.name))
        case "column":
            return facts.unit !== ""
                ? qsTr("“%1” needs a column in %2 for “%3” in every run.").arg(root.named(facts.name)).arg(facts.unit).arg(facts.column)
                : qsTr("“%1” needs a column without unit for “%2” in every run.").arg(root.named(facts.name)).arg(facts.column)
        case "no-input-column":
            return qsTr("The analysis has no input “%1”; its inputs are: %2.").arg(facts.column).arg(facts.columns.join(", "))
        case "no-column-chosen":
            return qsTr("No column was chosen for “%1”.").arg(facts.column)
        case "unit-differs":
            return qsTr("In “%1” the column “%2” is in %3, but the analysis needs %4.").arg(facts.run).arg(facts.column)
                .arg(facts.unit !== "" ? facts.unit : qsTr("no unit")).arg(facts.wanted !== "" ? facts.wanted : qsTr("no unit"))
        case "no-run-column":
            return qsTr("“%1” has no column “%2”.").arg(facts.run).arg(facts.column)
        case "text-column":
            return qsTr("In “%1” the column “%2” holds text, not numbers.").arg(facts.run ?? "").arg(facts.column)
        case "no-column":
            return qsTr("The column “%1” is not in the table.").arg(facts.column)
        case "record-format":
            return qsTr("A run was written by a version of NanoApp that this one cannot read.")
        case "unreadable":
            return qsTr("A run could not be read.") + SettingsWords.toolSaid(facts.reason ?? "", qsTr("The reader"))
        case "plugin-unusable":
        case "no-plugin":
        case "no-entry":
        case "many-entries":
            return SettingsWords.problemText({ problemCode: inner, problemFacts: facts, problem: "" })
        case "not-found": // a run that is gone or has no record: one cause, named, never by its path
            return (facts.run ?? "") !== "" ? qsTr("“%1” is not there any more.").arg(facts.run) : qsTr("One of the runs is not there any more.")
        case "not-fit":
            return detail !== "" ? detail : qsTr("This analysis does not fit these runs.")
        case "invalid":
            return qsTr("A field of the form is not right.")
        case "busy":
            return qsTr("An analysis is running: wait for it to end.")
        case "refused":
            return detail !== "" ? detail : qsTr("The analysis could not start.")
        case "stopped":
            return qsTr("The analysis was stopped before it began.")
        case "not-writable":
            return qsTr("The project folder cannot be written to.")
        case "os-error":
            return detail !== "" ? qsTr("The system said: %1").arg(detail) : qsTr("The system refused.")
        case "failed":
        case "internal":
            return qsTr("Something went wrong inside NanoApp.")
        default: // a code nobody worded: the core's own sentence, when it gave one
            return detail !== "" ? detail : qsTr("Something went wrong inside NanoApp.")
        }
    }

    // What an analysis that ended with an error says, under its form: the error is the plugin's own
    // text, so it is quoted apart and never inside a sentence of ours.
    function failure(error) {
        return qsTr("The analysis failed.") + SettingsWords.toolSaid(error, qsTr("The plugin"))
    }

    // What `said` (`{kind: "refusal", action, code, detail}` or `{kind: "failure", error}`; null: nothing)
    // reads as, in the language of the day.
    function say(said) {
        if (said === null || said === undefined)
            return ""
        return said.kind === "failure" ? root.failure(said.error) : root.refusal(said.action, said.code, said.detail)
    }

    // The facts a refusal carries: its detail is them as JSON (plain text for `os-error`, the sentence of an uncoded one).
    function factsOf(code, detail) {
        if (code === "os-error" || typeof detail !== "string" || detail.charAt(0) !== "{")
            return {}
        try {
            return JSON.parse(detail)
        } catch (error) {
            return {}
        }
    }

    // An analysis' declared name (a text, or one per language) in the language of the day.
    function named(name) {
        if (name === undefined || name === null)
            return ""
        return typeof name === "string" ? name : (name[Language.language] ?? name.en ?? "")
    }

    // Under a column's choice: what is wrong with it (`Analyses.check` problem for "column@<name>").
    function columnProblem(problem) {
        return problem.code === "empty" ? qsTr("choose a column") : qsTr("not a column of these runs")
    }
}
