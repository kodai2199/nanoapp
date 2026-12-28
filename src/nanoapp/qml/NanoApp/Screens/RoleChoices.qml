pragma Singleton
import QtQuick
import NanoApp.Bridge

// Whether the picks of the open experiment's roles are the ones a person confirmed. The project keeps that choice, so the
// two are compared: a flag set by a press would have to be taken back by everything that moves a pick.
QtObject {
    // the refs of the experiments with an Edit of their connections open: a changed channel is saved at once, so
    // the comparison alone would not wait. Here, not on the page: the sheet of the next run asks too
    property var editing: []
    function edit(ref: string) {
        editing = [...editing, ref]
    }
    function settle(ref: string) {
        editing = editing.filter(item => item !== ref)
    }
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
    // `role` has the channels it needs and the project's connections hold exactly them (a channel the instruments
    // suggested but nobody chose is not saved; a role left at None is saved as none)
    function kept(role: var): bool {
        const picked = (Run.picks[role.name] ?? []).map(pick => pick.channel)
        const wired = ExperimentConnections.roles.find(item => item.name === role.name)
        if (picked.length < needed(role) || wired === undefined || !present(role))
            return false
        return (wired.how === "saved" ? wired.choice : "") === picked.join(", ")
    }
    // every role's picks are the saved choice, and no Edit is open on the experiment
    function confirmed(ref: string, roles: var): bool {
        return !editing.includes(ref) && roles.every(role => kept(role))
    }
}
