pragma Singleton
import QtQuick
import NanoApp.Bridge

// One translated sentence for every failure code of the bridges: what went wrong and what to do.
QtObject {
    // The sentence for a damaged settings file, whose copy is kept at `path`.
    // Not a failure a bridge signals: `Shell.settingsProblem` says it.
    function damagedSettings(path) {
        return qsTr("The settings file could not be read, so NanoApp started with the default settings. A copy of the file is kept in %1.").arg(path)
    }

    // The sentence for an unusable data folder; the system's own reason is shown apart from it.
    function folderProblem(code) {
        return qsTr("NanoApp cannot use the data folder. Choose another folder in Settings, or change the folder’s permissions.")
    }

    // Why New user and New project are disabled while the data folder cannot be used.
    function blocked() {
        return qsTr("The data folder cannot be used. Choose another one in Settings first.")
    }

    // The header's second crumb inside a project: its path, named as a project.
    function projectCrumb(path) {
        return qsTr("Project: %1").arg(path.split("/").join(" / "))
    }

    // A problem (`{code, facts, words, short}` as a bridge says it) in the app's language: its
    // sentence, or `fallback` ("" if none) for none (an empty map): the sentence a record or a plugin keeps
    // for a failure nobody coded. QML never builds a sentence from the facts.
    function said(problem, fallback) {
        return problem?.words?.[Language.language] ?? problem?.words?.en ?? fallback ?? ""
    }

    // The problem in a few words, for a card of two lines.
    function saidShort(problem) {
        return problem?.short?.[Language.language] ?? problem?.short?.en ?? ""
    }

    // A refused action of the Runs screen, in one sentence: what was refused, then why.
    // Notes kept until they can be saved are not lost: their sentence says so whole.
    function refusal(action, problem) {
        if (problem?.code === "notes-held" || problem?.code === "notes-wait")
            return said(problem)
        return qsTr("Could not %1: %2").arg(RunWords.verb(action)).arg(said(problem))
    }

    // Whether a bridge said a problem here (an empty map: none).
    function has(problem) {
        return problem?.code !== undefined
    }
}
