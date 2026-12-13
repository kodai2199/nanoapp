pragma Singleton
import QtQuick
import NanoApp.Bridge

// One translated sentence for every failure code of the bridges: what went wrong and what to do.
QtObject {
    // The sentence for a damaged settings file, whose copy is kept at `path`.
    // Not a failure a bridge signals: `Shell.settingsProblem` says it.
    readonly property string kind: "damaged-settings"

    function damagedSettings(path) {
        return text(kind, path)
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
    // sentence, or "" for none (an empty map). QML never builds a sentence from the facts.
    function said(problem) {
        return problem?.words?.[Language.language] ?? problem?.words?.en ?? ""
    }

    // The problem in a few words, for a card of two lines.
    function saidShort(problem) {
        return problem?.short?.[Language.language] ?? problem?.short?.en ?? ""
    }

    // Whether a bridge said a problem here (an empty map: none).
    function has(problem) {
        return problem?.code !== undefined
    }

    function text(code, detail) {
        switch (code) {
        case "empty-name":
            return qsTr("Type a name first.")
        case "exists":
            return qsTr("“%1” already exists here. Choose another name.").arg(detail)
        case "not-found":
            return detail !== ""
                ? qsTr("“%1” is not there any more. It was moved or removed outside NanoApp. The list is up to date now.").arg(detail)
                : qsTr("That is not there any more. It was moved or removed outside NanoApp. The list is up to date now.")
        case "not-writable":
            return qsTr("NanoApp may not write there (%1). Choose another folder, or change the folder’s permissions.").arg(detail)
        case "no-trash":
            return qsTr("This system has no trash to move it to (%1), so nothing was removed. NanoApp never deletes outright.").arg(detail)
        case "count-changed":
            return qsTr("The number of runs changed while you were deciding (now %1). Nothing was removed; look again and confirm once more.").arg(detail)
        case "project-open":
            return qsTr("This project is open. Leave it first, then rename it.")
        case "in-run":
            return qsTr("A run is writing in this project. Wait for it to end, then rename it.")
        case "separator":
            return qsTr("A name cannot contain a slash or a backslash.")
        case "invalid":
            return qsTr("“%1” cannot be used here. A name needs at least one letter or digit, and a folder must be given with its full path.").arg(detail)
        case "os-error":
            return qsTr("The system reported a problem: %1. Nothing was changed. Try again, or check the folder.").arg(detail)
        case "damaged-settings":
            return qsTr("The settings file could not be read, so NanoApp started with the default settings. A copy of the file is kept in %1.").arg(detail)
        default:
            return detail !== ""
                ? qsTr("Something went wrong: %1").arg(detail)
                : qsTr("Something went wrong. Nothing was changed.")
        }
    }
}
