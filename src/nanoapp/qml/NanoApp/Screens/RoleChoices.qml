pragma Singleton
import QtQuick
import NanoApp.Bridge

// Whether the picks of the open experiment's roles are the ones a person confirmed. The project keeps that choice, so the
// two are compared: a flag set by a press would have to be taken back by everything that moves a pick.
QtObject {
    // the fewest channels a role takes: a list says its own, which may be none
    function needed(role: var): int {
        return role.shape === "optional" ? 0 : role.shape === "list" ? role.min ?? 0 : 1
    }
    // `role` has the channels it needs and the project's connections hold exactly them (a channel the instruments
    // suggested but nobody chose is not saved; a role left at None is saved as none)
    function kept(role: var): bool {
        const picked = (Run.picks[role.name] ?? []).map(pick => pick.channel)
        const wired = ExperimentConnections.roles.find(item => item.name === role.name)
        if (picked.length < needed(role) || wired === undefined)
            return false
        return (wired.how === "saved" ? wired.choice : "") === picked.join(", ")
    }
    function all(roles: var): bool {
        return roles.every(role => kept(role))
    }
}
