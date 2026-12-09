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

    // A refusal of the core, as one sentence.
    function bench(code, detail) {
        switch (code) {
        case "empty-name":
            return qsTr("Type a name first.")
        case "bad-name":
            return qsTr("A name can use letters, digits, - and _ (40 at most).")
        case "exists":
            return qsTr("There is already an instrument called “%1”. Choose another name.").arg(detail)
        case "not-found":
            return qsTr("“%1” is not there any more.").arg(detail)
        case "unknown-driver":
            return qsTr("Choose a model first.")
        case "empty-address":
            return qsTr("Type an address first.")
        case "busy":
            return detail === "zeroing" ? qsTr("Outputs are going to zero. Try again in a moment.")
                : detail === "paused" ? qsTr("The bench is paused for a run.")
                : qsTr("Wait for the channel to arrive.")
        case "in-run":
            return detail !== "" ? qsTr("A run is using %1: wait for it to end.").arg(detail) : qsTr("A run goes: wait for it to end.")
        case "address-in-use":
            return qsTr("%1 is already at this address.").arg(detail)
        case "close-failed":
            if (detail === "close-still-running")
                return qsTr("The bench was still closing. Check the instruments.")
            if (detail === "close-failed")
                return qsTr("The bench did not close cleanly: check the instruments.")
            return detail !== "" ? qsTr("NanoApp could not confirm these channels at zero: %1. Check the instruments.").arg(detail) : qsTr("NanoApp could not confirm that the channels are at zero. Check the instruments.")
        case "kept": {
            // detail: [role, channel, value, unit] (value null when the instrument would not tell)
            const parts = typeof detail === "string" ? [detail] : detail
            const name = BenchWords.roleNameOf(Bench.roles, String(parts[0]))
            return typeof parts[2] === "number"
                ? qsTr("%1 is kept on at %2: zero it on the bench first.").arg(name).arg(RunWords.reading(parts[2], parts[3] ?? ""))
                : qsTr("%1 is kept on: zero it on the bench first.").arg(name)
        }
        case "output-not-zero":
            return qsTr("Bring outputs to zero first.")
        case "below-output":
            return qsTr("Below what the channel is at now (%1).").arg(detail)
        case "unknown-channel":
            return qsTr("There is no such channel (%1).").arg(detail)
        case "wrong-kind":
            return qsTr("That instrument cannot do this role.")
        case "taken":
            return qsTr("That channel is used by %1.").arg(BenchWords.roleNameOf(Bench.roles, detail))
        case "limits-set":
            return qsTr("%1 has limits already.").arg(BenchWords.roleNameOf(Bench.roles, detail))
        case "not-warned":
            return qsTr("Read the warning first.")
        case "too-early":
            return qsTr("Not yet: wait for the countdown.")
        case "not-bound":
            return qsTr("Choose a channel for %1 first.").arg(BenchWords.roleNameOf(Bench.roles, detail))
        case "not-connected":
            return qsTr("%1 is not connected.").arg(detail)
        case "no-limits":
            return qsTr("Set the limits of %1 first.").arg(BenchWords.roleNameOf(Bench.roles, detail))
        case "no-setting":
            return qsTr("%1 has nothing to set.").arg(BenchWords.roleNameOf(Bench.roles, detail))
        case "beyond-limit":
            return qsTr("Beyond the safety limit (%1).").arg(detail)
        case "not-saved":
            return qsTr("Nothing was changed: the file could not be written (%1).").arg(detail)
        case "closed":
            return qsTr("The bench is not open.")
        case "os-error":
            return qsTr("The system reported a problem: %1. Nothing was changed.").arg(detail)
        case "open":
        case "internal":
            return detail !== "" ? qsTr("Something went wrong: %1").arg(detail) : qsTr("Something went wrong. Nothing was changed.")
        default:
            return detail !== "" ? qsTr("Something went wrong: %1").arg(detail) : qsTr("Something went wrong. Nothing was changed.")
        }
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
        case "damaged-user-settings":
            return qsTr("The settings file %1 cannot be read, so the choice was not saved. Repair or remove that file.").arg(detail)
        default:
            return detail !== ""
                ? qsTr("Something went wrong: %1").arg(detail)
                : qsTr("Something went wrong. Nothing was changed.")
        }
    }
}
