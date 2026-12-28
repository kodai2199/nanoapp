pragma Singleton
import QtQuick
import NanoApp.Bridge

// What the Connections card asks of the open experiment's roles. Whether they are confirmed is the bridge's word
// (`Run.confirmed`), never worked out here.
QtObject {
    // the fewest channels a role takes: a list says its own, which may be none
    function needed(role: var): int {
        return role.shape === "optional" ? 0 : role.shape === "list" ? role.min ?? 0 : 1
    }
    // every channel picked for `role` is one the instruments offer it
    function present(role: var): bool {
        return (Run.picks[role.name] ?? []).every(pick => role.offered.some(item => item.channel === pick.channel))
    }
    // the check's word on the first of `roles` with a channel the instruments lack (picked, or dropped from a run
    // taken back), or undefined
    function lost(roles: var): var {
        return roles.map(role => Run.problems[role.name]).find(problem => problem?.code === "not-on-instruments")
    }
}
