pragma ComponentBehavior: Bound
import QtQml
import NanoApp.Bridge
import NanoApp.Screens

// What the experiment's page knows from `Run` and `Queue`: whose run it shows, whether it is going or has
// ended, how it ended, what keeps Start off, and the state tag. Nothing is drawn or changed here.
QtObject {
    id: root
    readonly property var experiment: Run.experiment
    readonly property var parameters: root.experiment.parameters ?? []
    readonly property var blocker: Run.blocker
    // The run is one, whatever experiment is shown: this page shows it only when it is this
    // experiment's (`Run.runShown`); another one shows its own form (the run bar tells the run).
    readonly property bool mine: Run.runShown
    readonly property bool elsewhere: Run.busy && !root.mine
    readonly property string runState: root.mine ? Run.state : "idle" // lint-ok: the bridge's state name, not shown
    readonly property var result: root.mine ? Run.result : ({})
    readonly property var runPlots: root.mine ? Run.plots : []
    readonly property bool going: Run.busy && root.mine
    // The form is the running one's: locked. Another experiment's form stays free, to set up the next measurement.
    readonly property bool formLocked: Run.locked && root.mine
    // A run has ended (`Run.result` is {} until then) and nothing goes now: the result line, its actions.
    readonly property bool ended: root.result.state !== undefined
    readonly property bool afterRun: root.ended && !root.going
    readonly property string outcome: root.ended ? RunWords.outcome(root.result.state) : ""
    readonly property bool failed: root.outcome === "failed"
    readonly property bool notSafe: root.ended && (root.result.safe === false || (root.result.notSafe ?? []).length > 0)
    // Pause holds a run at its next checkpoint: only one that runs, or one that is held (Resume).
    readonly property bool canPause: root.runState === "running" || root.runState === "paused"
    // What is wrong with this form itself (a run going elsewhere passes): it cannot be queued either.
    readonly property bool queueable: Run.ownBlocker.code === undefined
    // The reason the line gives: while another experiment runs, the form's own one before "a run is going".
    readonly property var lineBlocker: root.elsewhere && !root.queueable ? Run.ownBlocker : root.blocker
    readonly property bool blocked: root.lineBlocker.code !== undefined
    // The line under Start is shown (a run going elsewhere says "a run is going" at the run bar, not here).
    readonly property bool noteShown: root.blocked && !root.going && !(root.elsewhere && root.lineBlocker.code === "run-active")
    // The same, said as the refusal says it: a role with no channel is "needs a channel", not "not valid".
    readonly property var lineWords: root.lineBlocker.code === "field"
        && ["not-picked", "no-bench-channel"].includes(Run.problems[root.lineBlocker.detail[0]]?.code) // lint-ok: codes, not shown
        ? ({ code: "missing-role", detail: [root.lineBlocker.detail[0]] }) : root.lineBlocker // lint-ok: codes, not shown
    readonly property var line: root.blocked ? ({ text: ExperimentWords.startLine(root.lineWords, root.parameters, ExperimentWords.finished(Run.busy, Run.state)),
        action: ExperimentWords.startAction(root.lineWords, ExperimentWords.finished(Run.busy, Run.state)) }) : ({ text: "", action: "" })
    // This form already waits in the queue (just added, or an earlier one with the same parameters),
    // ... and as it stands now: an edit after it was added is another run, not yet in the queue.
    readonly property bool queuedHere: Queue.entries.some(entry => entry.kind === "run" && entry.experiment === root.ref
        && Object.keys(entry.values).every(name => Run.values[name] === undefined || String(Run.values[name]) === String(entry.values[name])))
    readonly property string ref: root.experiment.ref ?? ""
    readonly property bool queueHeld: Queue.held.code !== undefined
    // Hold after this run: offered while the queue goes, a run goes and a run waits; once asked, the line and Undo.
    readonly property bool holdAfterShown: Queue.on && root.going && Queue.waiting > 0 && !Queue.holdAfter
    readonly property bool holdsAfterShown: Queue.on && root.going && Queue.holdAfter
    // One tag: the state of the run, and which run of the queue it is while the queue goes.
    readonly property string stateText: {
        const state = root.going ? RunWords.going(Run.state) : root.ended ? (root.notSafe ? RunWords.endingNotSafe(root.outcome) : RunWords.ending(root.outcome)) : qsTr("Ready to configure")
        return root.mine && (Queue.on || Queue.held.code === "point") && Queue.position > 0 ? qsTr("%1 · %2").arg(state).arg(ExperimentWords.queuePosition(Queue.position, Queue.total)) : state
    }
}
