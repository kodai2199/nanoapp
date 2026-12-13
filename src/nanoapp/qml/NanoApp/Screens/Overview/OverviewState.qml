pragma ComponentBehavior: Bound
import QtQml
import NanoApp.Bridge
import NanoApp.Screens

// What the Overview knows from the bridges: whether a run goes, which steps of the project are done, the next
// step and the bench's one line. Nothing drawn or changed here.
QtObject {
    id: root
    // What the project has: a run (going, queued or saved) and an instrument on the bench. A card is live once
    // its step is done, else it is a step of the checklist.
    readonly property bool going: Run.view.busy || Queue.on
    // The experiment the run belongs to (the shown one when the run does not say).
    readonly property string runExperiment: Run.runExperiment !== "" ? Run.runExperiment : (Run.experiment.name ?? "")
    readonly property bool hasRuns: Runs.runCount > 0 || root.going
    readonly property bool benchLive: Bench.instruments.length > 0 || root.hasRuns
    // The step to do now: 1 (the bench) or 2 (an experiment); 0 once all is done.
    readonly property int stepNow: !root.benchLive ? 1 : !root.hasRuns ? 2 : 0
    readonly property var offer: Experiments.offers.find(item => item.ref === Experiments.lastUsed)
    readonly property bool canRun: root.offer !== undefined && root.offer.canStart
    // The next step, in a word: "show" (the run going), "run" (the last experiment again), "bench" (set it up) or
    // "experiment" (choose one).
    readonly property string step: root.going ? "show" : root.canRun ? "run" : !Bench.ready ? "bench" : "experiment" // lint-ok: codes, not shown
    readonly property var benchLine: BenchWords.summary({
        opening: Bench.opening, inRun: Bench.lent, ready: Bench.ready,
        notSafe: Bench.active && !Bench.closing && !Bench.stuck && !Bench.zeroing ? Bench.notSafe : [],
        canZero: Bench.canZero && !Bench.zeroing, waiting: Bench.waiting, instruments: Bench.instruments,
        roles: Bench.roles, lists: Bench.lists
    })
}
