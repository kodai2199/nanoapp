pragma ComponentBehavior: Bound
import QtQml
import NanoApp.Bridge
import NanoApp.Screens

// What the experiment's page knows from `Run` and `Queue`: whose run it shows, whether it is going or has
// ended, how it ended, what keeps Start off, and the state tag. Nothing is drawn or changed here.
QtObject {
    id: root
    readonly property var experiment: Run.experiment
    // the connections are not confirmed (the form says): Start and Add to runs queue wait
    property bool needsConfirm: false
    readonly property var parameters: root.experiment.parameters ?? []
    readonly property var blocker: Run.blocker
    // The run is one, whatever experiment is shown: this page shows it only when it is this
    // experiment's (`Run.runShown`); another one shows its own form (the run bar tells the run).
    readonly property bool mine: Run.runShown
    readonly property bool elsewhere: Run.view.busy && !root.mine
    readonly property string runState: root.mine ? Run.view.state : "idle" // lint-ok: the bridge's state name, not shown
    readonly property var runPlots: root.mine ? Run.plots : []
    readonly property bool going: Run.view.busy && root.mine
    // The form is the running one's: locked. Another experiment's form stays free, to set up the next measurement.
    readonly property bool formLocked: Run.locked && root.mine
    // A run has ended (its state is an outcome) and nothing goes now: the result line, its actions.
    readonly property string outcome: root.mine ? Run.view.outcome : ""
    readonly property bool ended: root.outcome !== ""
    readonly property bool afterRun: root.ended && !root.going
    // Its folder is there: not one that never came to be, nor one put in the trash from Runs.
    readonly property bool kept: (Run.view.folder ?? "") !== ""
    readonly property bool failed: root.outcome === "failed"
    readonly property bool notSafe: root.ended && (Run.view.safe === false || Run.view.notSafe.length > 0)
    // Pause stops a run at its next checkpoint: only one that runs, or one that is paused (Resume).
    readonly property bool canPause: root.runState === "running" || root.runState === "paused"
    // What is wrong with this form itself (a run going elsewhere passes): it cannot be queued either.
    readonly property bool queueable: Run.ownBlocker.code === undefined
    // The reason the line gives: while another experiment runs, the form's own one before "a run is going".
    readonly property var lineBlocker: root.elsewhere && !root.queueable ? Run.ownBlocker : root.blocker
    readonly property bool blocked: root.lineBlocker.code !== undefined
    // The line under Start is shown (a run going elsewhere says "a run is going" at the run bar, not here).
    readonly property bool noteShown: root.blocked && !root.going && !(root.elsewhere && root.lineBlocker.code === "run-active")
    // A reason that belongs to a card goes on that card's tag (`setupReason`, `wiresReason`), red,
    // and not under Start: the line stays for a reason no card holds (a run going elsewhere, the
    // plugin being prepared, instruments not open, a connections reason when the page has none).
    readonly property var roleNames: (root.experiment.roles ?? []).map(role => role.name)
    readonly property bool tagged: root.noteShown && !root.preparing
    // wrong fields: a role's (and its pick's settings') belong to Connections, the others to Set up the run
    readonly property var wrongNames: root.tagged ? Object.keys(Run.problems) : []
    readonly property var wiresWrong: root.wrongNames.filter(name => root.roleNames.some(role => name === role || name.startsWith(role + ".")))
    readonly property var setupWrong: root.wrongNames.filter(name => !root.wiresWrong.includes(name))
    readonly property string setupReason: root.setupWrong.length === 0 ? ""
        : root.setupWrong.length === 1 && Messages.saidShort(Run.problems[root.setupWrong[0]]) !== "" ? Messages.saidShort(Run.problems[root.setupWrong[0]])
        : qsTr("%n value(s) to fix", "", root.setupWrong.length)
    // a blocker the instruments' side holds (the way out leads there)
    readonly property bool wiresBlocked: root.tagged && root.roleNames.length > 0 && root.wiresWrong.length === 0
        && ExperimentWords.blockerAction(root.lineBlocker, false) === "instruments" // lint-ok: code, not shown
    readonly property string wiresReason: root.wiresWrong.length > 0 ? Messages.saidShort(Run.problems[root.wiresWrong[0]])
        : root.wiresBlocked ? Messages.saidShort(root.lineBlocker) : ""
    readonly property string wiresAction: root.wiresBlocked ? ExperimentWords.startAction(root.lineBlocker, false) : ""
    readonly property bool lineShown: root.noteShown && root.setupReason === "" && root.wiresReason === ""
    // This experiment's offer: its plugin's environment may be building (`offer.preparing`).
    readonly property var offer: Experiments.offers.find(item => item.ref === root.ref)
    readonly property bool preparing: root.offer?.preparing === true
    // The clock, in seconds, that the build's time is counted on (`offer.since` is on it too).
    property real now: Date.now() / 1000
    readonly property var preparingLine: root.preparing ? ExperimentWords.status(root.offer, root.now, false, Experiments.prepareProgress[root.offer.plugin]) : ({ tone: "", text: "", action: "" })
    readonly property var line: root.preparing && root.blocked ? ({ text: root.preparingLine.text, action: root.preparingLine.action, tone: root.preparingLine.tone })
        : root.blocked ? ({ text: ExperimentWords.blocker(root.lineBlocker, ExperimentWords.finished(Run.view.busy, Run.view.outcome)),
        action: ExperimentWords.startAction(root.lineBlocker, ExperimentWords.finished(Run.view.busy, Run.view.outcome)), tone: "warn" }) : ({ text: "", action: "", tone: "" })
    property Timer clock: Timer {
        interval: 1000
        repeat: true
        running: root.preparing
        triggeredOnStart: true
        onTriggered: root.now = Date.now() / 1000
    }
    // This form already waits in the queue (just added, or an earlier one with the same parameters),
    // ... and as it stands now: an edit after it was added is another run, not yet in the queue.
    readonly property bool queuedHere: Queue.entries.some(entry => entry.kind === "run" && entry.experiment === root.ref
        && Object.keys(entry.values).every(name => Run.values[name] === undefined || String(Run.values[name]) === String(entry.values[name])))
    readonly property string ref: root.experiment.ref ?? ""
    // Hold after this run: offered while the queue goes, a run goes and a run waits; once asked, the line and Undo.
    readonly property bool holdAfterShown: Queue.on && root.going && Queue.waiting > 0 && !Queue.holdAfter
    readonly property bool holdsAfterShown: Queue.on && root.going && Queue.holdAfter
    // One tag: the state of the run, and which run of the queue it is while the queue goes.
    readonly property string stateText: {
        const state = root.going ? RunWords.going(Run.view.state) : root.ended ? (root.notSafe ? RunWords.outcomeNotSafe(root.outcome) : RunWords.outcomeText(root.outcome)) : ""
        return state !== "" && root.mine && (Queue.on || Queue.held.code === "held-point") && Queue.position > 0 ? qsTr("%1 · %2").arg(state).arg(ExperimentWords.queuePosition(Queue.position, Queue.total)) : state
    }
}
