pragma Singleton
import QtQuick
import NanoApp.Bridge

// The words of the Analyse sheet: the few words the list shows for what the runs lack, and the failure of a job.
QtObject {
    id: root

    // Why an analysis does not fit the chosen runs (`Analyses.offer` item with `fits: false`), in a few words.
    function lack(item) {
        return Messages.saidShort(item.problem)
    }

    // The muted line under the list: how many analyses need what the runs lack.
    function lackingLine(count) {
        return qsTr("%n more need columns these runs lack", "", count)
    }

    // What an analysis that ended with an error says, under its form: the error is the plugin's own
    // text, so it is quoted apart and never inside a sentence of ours.
    function failure(error) {
        return qsTr("The analysis failed.") + SettingsWords.toolSaid(error, qsTr("The plugin"))
    }

    // What `said` (a problem the bridge said, or `{kind: "failure", error}`; null: nothing) reads as, in
    // the language of the day.
    function say(said) {
        if (said === null || said === undefined)
            return ""
        if (said.kind !== "failure")
            return Messages.said(said)
        // a plugin's own text (the `error` code) is quoted apart; any other problem is its sentence
        return said.error.code === "error"
            ? root.failure(said.error.facts.detail)
            : qsTr("The analysis failed.") + " " + Messages.said(said.error)
    }
}
