pragma Singleton
import QtQuick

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

    // Why New user and New group are disabled while the data folder cannot be used.
    function blocked() {
        return qsTr("The data folder cannot be used. Choose another one in Settings first.")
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
        case "separator":
            return qsTr("A name cannot contain a slash or a backslash. To put a group inside another, choose it under “Inside”.")
        case "invalid":
            return qsTr("“%1” cannot be used here. A name needs at least one letter or digit, and a folder must be given with its full path.").arg(detail)
        case "os-error":
            return qsTr("The system reported a problem: %1. Nothing was changed. Try again, or check the folder.").arg(detail)
        case "damaged-settings":
            return qsTr("The settings file could not be read, so NanoApp started with the default settings. A copy of the file is kept in %1.").arg(detail)
        case "damaged-profile":
            return qsTr("The profile file %1 cannot be read, so the choice was not saved. Repair or remove that file.").arg(detail)
        default:
            return detail !== ""
                ? qsTr("Something went wrong: %1").arg(detail)
                : qsTr("Something went wrong. Nothing was changed.")
        }
    }
}
