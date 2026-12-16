pragma Singleton
import QtQuick
import NanoApp.Bridge

// The words of the overview, and the sentences the Help sheet says of the same three things: said once here, so
// the translation is one.
QtObject {
    // What a thing of the chain is, in one sentence: "instruments", "experiment" or "run".
    function fit(name) {
        switch (name) {
        case "instruments":
            return qsTr("The instruments connected to this PC, and which channel does what in this project, each with its safety limits.")
        case "experiment":
            return qsTr("A kind of measurement that a plugin offers: a form of parameters and a plot.")
        case "run":
            return qsTr("One measurement: an experiment started once, with its parameters, data, plot and log, saved in its own folder.")
        default:
            return ""
        }
    }

    // The line under the project's name: "Project · 9 runs · last 21 May 2026"; a project with no run is new.
    function subtitle(count, last) {
        return count > 0 ? qsTr("Project · %1 · last %2").arg(RunWords.runsText(count)).arg(last) : qsTr("Project · new: three steps to the first run")
    }

    // The header's main button, by the step: "run" (the last used experiment, by name), "instruments", "experiment" or "show".
    function nextText(step, name) {
        switch (step) {
        case "run":
            return qsTr("Open %1").arg(name)
        case "instruments":
            return qsTr("Set up the instruments")
        case "show":
            return qsTr("Show the run")
        default:
            return qsTr("Choose experiment")
        }
    }

    // The title of a step of the checklist (1 to 3).
    function stepTitle(number) {
        return number === 1 ? qsTr("Set up the instruments") : number === 2 ? qsTr("Pick an experiment") : qsTr("Your runs appear here")
    }

    // What a step is, in a sentence.
    function stepText(number) {
        switch (number) {
        case 1:
            return qsTr("Add the instruments connected to this PC, then choose which channel plays each role and its safety limits.")
        case 2:
            return qsTr("Choose what to measure: each experiment says what it needs from the instruments, and its form starts from the last parameters used.")
        default:
            return qsTr("Every run is saved in this project with its parameters, data, plot and log.")
        }
    }

    // The instruments step's state line while no instrument is added.
    function noInstruments() {
        return qsTr("No instruments yet")
    }

    // What the Runs card says of the run going and the queue: "Running: S12 · Transfer curve · 0:42 left",
    // "2 more in the queue", or that nothing goes. `left` is seconds (-1: not known), `waiting` the entries after it,
    // `paused` a run that is paused ("Paused: S12 · Transfer curve").
    function runLine(going, title, left, waiting, paused) {
        const parts = []
        if (going && paused)
            parts.push(qsTr("Paused: %1").arg(title))
        else if (going)
            parts.push(left !== null ? qsTr("Running: %1 · %2 left").arg(title).arg(Format.elapsed(left)) : qsTr("Running: %1").arg(title))
        if (waiting > 0)
            parts.push(qsTr("%n more in the queue", "", waiting))
        return parts.length > 0 ? parts.join(" · ") : qsTr("Nothing running · queue empty")
    }
}
