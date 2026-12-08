pragma Singleton
import QtQuick

// The words of the Analyse sheet: what the Analyses bridge says in codes, as the words people read.
QtObject {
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
        switch (code) {
        case "not-found":
            return qsTr("One of the runs is not there any more.")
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
        default:
            return qsTr("Something went wrong inside NanoApp.")
        }
    }

    // What an analysis that ended with an error says, under its form (the error is the analysis' own text).
    function failure(error) {
        return qsTr("The analysis failed: %1").arg(error)
    }

    // Under a column's choice: what is wrong with it (`Analyses.check` problem for "column@<name>").
    function columnProblem(problem) {
        return problem.code === "empty" ? qsTr("choose a column") : qsTr("not a column of these runs")
    }
}
