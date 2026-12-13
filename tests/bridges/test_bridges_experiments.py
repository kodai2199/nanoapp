"""The Experiments bridge: what the open project's bench can run (M6 step 8a)."""

import threading
from pathlib import Path

import pytest
from nanoapp_core import environments


from nanoapp.bridges.experiments import _offer_map, blocker_said

from tests.bridges_support import until
from tests.run_support import (
    RunSet,
    collect_pairs,
    collect_refusals,
    project_folder,
    open_project,
    record_run,
)
from tools.fakes.run import make_offer
from nanoapp_sdk.problem import Problem

pytest_plugins = ("tests.bridges_support", "tests.run_support")


def test_an_offer_is_a_map_the_screen_can_read(run_set: RunSet) -> None:
    open_project(run_set)
    (offer,) = run_set.experiments.offers
    assert offer == {
        "ref": "plug:mod:exp",
        "name": "Transfer curve",
        "plugin": "plug",
        "version": "1.0",
        "roles": [
            {"name": "gate", "kind": "SourceMeter", "kindLabel": "Source meter"},
            {"name": "drain", "kind": "SourceMeter", "kindLabel": "Source meter"},
        ],
        # the declared labels (a parameter with none is named by its name)
        "parameters": [
            {"name": "vds", "label": "vds"},
            {"name": "n", "label": "n"},
            {"name": "mode", "label": "mode"},
            {"name": "fast", "label": "fast"},
            {"name": "tag", "label": "tag"},
        ],
        "canStart": True,
        "blocker": {},
        "blockers": [],
        "problem": {},
        "file": "",
        "preparing": False,
        "since": 0.0,
    }


def test_blockers_are_codes_with_a_list_of_details_and_the_first_one_leads(
    run_set: RunSet,
) -> None:
    run_set.controls.setup = lambda control: setattr(
        control,
        "offer_list",
        [
            make_offer(
                blockers=(
                    Problem("missing-role", {"role": "gate", "kind": "SourceMeter"}),
                    Problem("no-limits", {"role": "drain"}),
                )
            ),
            make_offer(
                name="Broken",
                plugin="bad",
                problem=Problem("manifest", {"detail": "line 3"}),
            ),
        ],
    )
    open_project(run_set)
    ok, bad = run_set.experiments.offers
    assert not ok["canStart"]
    assert (ok["blocker"]["code"], ok["blocker"]["facts"]) == (
        "missing-role",
        {"role": "gate", "kind": "SourceMeter"},
    )
    assert [b["code"] for b in ok["blockers"]] == ["missing-role", "no-limits"]
    assert bad["problem"]["code"] == "manifest" and not bad["canStart"]
    assert bad["problem"]["facts"] == {"detail": "line 3"}
    assert "line 3" in bad["problem"]["words"]["en"]
    assert bad["file"].endswith("pyproject.toml") and "bad" in bad["file"]


def test_the_list_is_read_off_the_window_thread_and_empties_with_the_project(
    run_set: RunSet,
) -> None:
    control = open_project(run_set)
    assert control.threads["offers"] != threading.current_thread().name
    assert run_set.experiments.offers
    run_set.base.shell.leaveProject()
    until(lambda: not run_set.experiments.offers, what="the list emptied")
    assert run_set.experiments.lastUsed == ""


def test_no_project_means_no_offers(run_set: RunSet) -> None:
    assert run_set.experiments.offers == [] and run_set.experiments.lastUsed == ""
    assert not run_set.experiments.loading


def test_last_used_is_the_experiment_of_the_projects_newest_run(
    run_set: RunSet,
) -> None:
    run_set.controls.setup = lambda control: setattr(
        control,
        "offer_list",
        [make_offer("Alpha", "p", "m:a"), make_offer("Beta", "p", "m:b")],
    )
    open_project(run_set)
    assert run_set.experiments.lastUsed == ""
    folder = project_folder(run_set)
    record_run(folder / "old", "Alpha", "2026-05-01T10:00:00+02:00")
    record_run(folder / "new", "Beta", "2026-05-02T10:00:00+02:00")
    run_set.experiments.reload()
    until(lambda: run_set.experiments.lastUsed == "p:m:b", what="the last used")


def test_the_list_is_read_again_when_the_bench_changes_and_after_reload(
    run_set: RunSet,
) -> None:
    control = open_project(run_set)
    before = len(control.called("offers"))
    run_set.base.bench.readyChanged.emit()
    until(lambda: len(control.called("offers")) > before, what="the bench change")
    before = len(control.called("offers"))
    control.offer_list = [make_offer("Other", "q", "m:o")]
    run_set.experiments.reload()
    until(
        lambda: [o["name"] for o in run_set.experiments.offers] == ["Other"],
        what="reload",
    )
    assert len(control.called("offers")) > before


def test_bursts_of_changes_are_read_once_per_interval(run_set: RunSet) -> None:
    control = open_project(run_set)
    until(lambda: not run_set.experiments.launching("reload"), what="the first read")
    before = len(control.called("offers"))
    for _ in range(50):
        run_set.base.bench.rolesChanged.emit()
    until(lambda: len(control.called("offers")) > before, what="a read")
    until(
        lambda: (
            not run_set.experiments.launching("reload")
            and not run_set.experiments._timer.isActive()
        ),
        what="quiet",
    )
    assert len(control.called("offers")) - before <= 3


def test_open_makes_the_experiment_the_run_bridges_and_shows_its_page(
    run_set: RunSet,
) -> None:
    open_project(run_set)
    seen = collect_pairs(run_set.experiments.done)
    run_set.experiments.open("plug:mod:exp")
    assert run_set.base.shell.section == "experiments"
    assert run_set.run.experiment["ref"] == "plug:mod:exp"
    assert seen == [("open", "plug:mod:exp")]


def test_open_refuses_an_unknown_and_an_unreadable_experiment(run_set: RunSet) -> None:
    run_set.controls.setup = lambda control: setattr(
        control,
        "offer_list",
        [
            make_offer(
                "Broken", "bad", "m:x", problem=Problem("manifest", {"detail": "no"})
            )
        ],
    )
    open_project(run_set)
    seen = collect_refusals(run_set.experiments.refusedProblem)
    run_set.experiments.open("nope")
    run_set.experiments.open("bad:m:x")
    assert seen == [
        ("open", "unknown-experiment", {"experiment": "nope"}),
        ("open", "plugin-damaged", {"experiment": "bad:m:x"}),
    ]
    assert run_set.base.shell.section != "experiments"


def test_prepare_builds_the_environment_in_a_job_and_the_offer_says_so(
    run_set: RunSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate, calls = threading.Event(), []

    def ensure(
        plugin: str,
        folder: Path,
        *,
        stop: threading.Event | None = None,
        **more: object,
    ) -> None:
        calls.append((plugin, folder, threading.current_thread().name, stop))
        assert gate.wait(20)

    monkeypatch.setattr(environments, "ensure", ensure)
    run_set.experiments.clock = lambda: 1000.0
    open_project(run_set)
    seen = collect_pairs(run_set.experiments.done)
    run_set.experiments.prepare("plug:mod:exp")
    (offer,) = run_set.experiments.offers
    assert offer["preparing"] and offer["since"] == 1000.0 and not offer["canStart"]
    until(lambda: calls, what="the build")
    assert calls[0][0] == "plug" and calls[0][1] == Path("/plugins/plug")
    assert calls[0][2] != threading.current_thread().name and calls[0][3] is not None
    gate.set()
    until(lambda: ("prepare", "plug:mod:exp") in seen, what="done")
    assert not run_set.experiments.offers[0]["preparing"]


def test_a_failed_build_is_a_refusal_with_the_cores_code_and_sentence(
    run_set: RunSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    def ensure(plugin: str, folder: Path, **more: object) -> None:
        raise environments.EnvironmentProblem(
            plugin,
            "build-failed",
            "Building the environment of plugin plug failed.\nerror: no\nsuch thing",
            "error: no\nsuch thing",
        )

    monkeypatch.setattr(environments, "ensure", ensure)
    open_project(run_set)
    seen = collect_pairs(run_set.experiments.prepareFailed)
    run_set.experiments.prepare("plug:mod:exp")
    until(lambda: seen, what="the refusal")
    ((plugin, problem),) = seen  # the plugin, and the tool's words only
    assert plugin == "plug" and problem["code"] == "environment"
    assert problem["facts"] == {
        "plugin": "plug",
        "cause": "build-failed",
        "detail": "error: no\nsuch thing",
    }
    assert "error: no / such thing" in problem["words"]["en"]
    assert not run_set.experiments.offers[0]["preparing"]


def test_cancel_prepare_stops_the_build(
    run_set: RunSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    started = threading.Event()

    def ensure(
        plugin: str, folder: Path, *, stop: threading.Event, **more: object
    ) -> None:
        started.set()
        assert stop.wait(20)
        raise environments.EnvironmentProblem(plugin, "cancelled", "Cancelled.")

    monkeypatch.setattr(environments, "ensure", ensure)
    open_project(run_set)
    done, refused = (
        collect_pairs(run_set.experiments.done),
        collect_refusals(run_set.experiments.refusedProblem),
    )
    run_set.experiments.prepare("plug:mod:exp")
    until(started.is_set, what="the build")
    run_set.experiments.cancelPrepare("plug:mod:exp")
    until(lambda: ("cancelPrepare", "plug:mod:exp") in done, what="the cancel")
    assert not refused and not run_set.experiments.offers[0]["preparing"]
    run_set.experiments.cancelPrepare("nope")
    assert refused == [("cancelPrepare", "unknown-experiment", {"experiment": "nope"})]


def test_the_plugin_folders_are_texts(run_set: RunSet) -> None:
    assert run_set.experiments.pluginFolders == []
    places = run_set.base.context.folders.settings / "plugins"
    places.mkdir(parents=True)
    assert run_set.experiments.pluginFolders == [str(places)]


def test_a_plugin_folder_can_be_shown_but_no_other(
    run_set: RunSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nanoapp.bridges import settings

    folder_opened: list[Path] = []
    monkeypatch.setattr(
        settings,
        "open_folder",
        lambda folder: folder_opened.append(Path(folder)) or True,
    )
    places = run_set.base.context.folders.settings / "plugins"
    places.mkdir(parents=True)
    done, refused = (
        collect_pairs(run_set.experiments.done),
        collect_refusals(run_set.experiments.refusedProblem),
    )
    run_set.experiments.showPluginFolder(str(places))
    assert folder_opened == [places] and done == [("showPluginFolder", str(places))]
    run_set.experiments.showPluginFolder(str(places.parent))
    assert folder_opened == [places]
    assert refused == [("showPluginFolder", "not-found", {"name": str(places.parent)})]


def test_shutdown_stops_a_build_and_leaves_no_thread(
    run_set: RunSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    started = threading.Event()

    def ensure(
        plugin: str, folder: Path, *, stop: threading.Event, **more: object
    ) -> None:
        started.set()
        stop.wait(20)

    monkeypatch.setattr(environments, "ensure", ensure)
    open_project(run_set)
    run_set.experiments.prepare("plug:mod:exp")
    until(started.is_set, what="the build")
    run_set.experiments.shutdown()
    assert not [
        t for t in threading.enumerate() if t.name.startswith("nanoapp-run-prepare")
    ]


DC = {"en": "DC source", "it": "Sorgente DC"}


def test_a_role_of_a_plugin_kind_has_the_label_its_driver_declares(
    run_set: RunSet,
) -> None:
    run_set.controls.setup = lambda control: setattr(
        control,
        "offer_list",
        [
            make_offer(
                roles=(("sources", "DCSource"), ("gate", "SourceMeter")),
                kind_labels={"DCSource": DC},
                blockers=(
                    Problem(
                        "wrong-kind",
                        {"role": "sources", "kind": "Voltmeter", "bound": "DCSource"},
                    ),
                ),
            )
        ],
    )
    open_project(run_set)
    (offer,) = run_set.experiments.offers
    assert [r["kindLabel"] for r in offer["roles"]] == ["DC source", "Source meter"]
    assert offer["blocker"]["facts"] == {
        "role": "sources",
        "kind": "Voltmeter",
        "bound": "DCSource",
    }
    assert offer["blocker"]["words"]["en"] == (
        "sources needs this kind of instrument: Voltmeter (not DC source)"
    )


def test_a_plugin_kind_is_labelled_in_italian_and_a_stranger_shows_its_name() -> None:
    offer = make_offer(
        roles=(("sources", "DCSource"), ("x", "Odd")), kind_labels={"DCSource": DC}
    )
    roles = _offer_map(offer, {}, "it")["roles"]
    assert [r["kindLabel"] for r in roles] == ["Sorgente DC", "Odd"]
    blocker = Problem(
        "wrong-kind", {"role": "sources", "kind": "Odd", "bound": "DCSource"}
    )
    said = blocker_said(blocker, offer.kind_labels)["words"]["it"]
    assert said == "sources richiede questo tipo di strumento: Odd (non Sorgente DC)"
    said = blocker_said(blocker)["words"]["it"]
    assert said == "sources richiede questo tipo di strumento: Odd (non DCSource)"


def test_a_build_that_ran_out_of_time_is_told_as_a_timeout(
    run_set: RunSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    def ensure(plugin: str, folder: Path, **more: object) -> None:
        raise environments.EnvironmentProblem(
            plugin, "build-failed", "timed out after 600 seconds.", "downloading", 600
        )

    monkeypatch.setattr(environments, "ensure", ensure)
    open_project(run_set)
    seen = collect_pairs(run_set.experiments.prepareFailed)
    run_set.experiments.prepare("plug:mod:exp")
    until(lambda: seen, what="the refusal")
    ((plugin, problem),) = seen  # the plugin, the cause, uv's words
    assert plugin == "plug" and problem["facts"]["cause"] == "build-timeout"
    assert problem["facts"]["detail"] == "downloading"
