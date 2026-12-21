"""What a plugin may read of an instrument: the core and the worker agree on it."""

from dataclasses import replace

from nanoapp_core import instrument_files
from nanoapp_sdk import Switch, driver, experiment, kinds, testing

ADDRESS = "TCPIP::192.168.0.7::INSTR"


class Level(kinds.Kind):
    methods = ("set_level", "level")
    setting = ("level", "V", "set_level")
    level = "level"
    at_end = ("zero", "keep")


@driver(
    name={"en": "Probe", "it": "Sonda"},
    channels=("a", "b"),
    switches={
        "check": Switch({"en": "Stop on off", "it": "Ferma"}),
        "fast": Switch("Fast", default=True),
    },
)
class Probe(Level):
    def connect(self, address=None):
        pass

    def set_level(self, channel, volts):
        pass

    def level(self, channel):
        return 0.0


def item(**switches):
    return instrument_files.Instrument(
        "p",
        "probe",
        ADDRESS,
        {"max_voltage": 5.0},
        {"b": {"max_step": 1.0}},
        switches=switches,
    )


def test_facts_hold_the_model_the_merged_limits_and_the_labelled_switches():
    spec = Probe.__nanoapp__.spec
    facts = instrument_files.facts_of(item(a={"check": True}), spec, "a")
    assert facts == {
        "limits": {"max_voltage": 5.0},
        "model": "Probe",
        "label": "p · a",
        "switches": {
            "check": {"label": {"en": "Stop on off", "it": "Ferma"}, "on": True},
            "fast": {"label": {"en": "Fast", "it": "Fast"}, "on": True},
        },
    }
    assert instrument_files.facts_of(item(), spec, "b")["limits"] == {
        "max_voltage": 5.0,
        "max_step": 1.0,
    }
    assert instrument_files.facts_of(item(), spec, None)["switches"] == {}


def test_facts_never_carry_an_address():
    facts = instrument_files.facts_of(item(), Probe.__nanoapp__.spec, "a")
    assert "TCPIP" not in repr(facts) and "192.168" not in repr(facts)


def test_the_core_and_the_worker_agree_on_which_switches_are_on():
    spec = Probe.__nanoapp__.spec
    for chosen in (
        {},
        {"check": True},
        {"fast": False},
        {"check": True, "fast": False},
    ):
        facts = instrument_files.facts_of(item(a=chosen), spec, "a")
        seen = {}

        def look(form):
            seen["form"] = {k: v["on"] for k, v in form.out.switches.items()}

        @experiment(name="Look", columns={"x": "V"}, check=look)
        def look_run(run, out: Level):
            seen["worker"] = dict(out_driver.switches["a"])
            run.emit(x=0.0)

        out_driver = Probe()
        testing.start(
            look_run, roles={"out": (out_driver, "a")}, switches={"out": chosen}
        ).wait()
        core = {k: v["on"] for k, v in facts["switches"].items()}
        assert seen["worker"] == core == seen["form"], chosen


def test_the_label_is_the_channel_as_the_connections_card_names_it():
    spec = Probe.__nanoapp__.spec
    wired = replace(item(), wired_to={"a": "back gate"})
    assert instrument_files.facts_of(wired, spec, "a")["label"] == "p · a — back gate"
    assert instrument_files.facts_of(wired, spec, "b")["label"] == "p · b"
    assert instrument_files.facts_of(wired, spec, None)["label"] == "p"
    assert ADDRESS not in instrument_files.facts_of(wired, spec, "a")["label"]
    assert instrument_files.facts_of(None, spec, "a")["label"] is None


def test_the_worker_reads_the_cores_label_in_every_hook_and_invents_none():
    """What the core sends in `roles` (one label for check, plan, confirm and start: they share one form) is
    what a Pick holds; a run made by `testing` has no core, so no label."""
    from nanoapp_core.formcheck import Chosen, roles_payload
    from nanoapp_sdk.declare.form import build_form

    spec = Probe.__nanoapp__.spec
    wired = replace(item(), wired_to={"a": "back gate"})
    seen = {}

    @experiment(
        name="Look",
        columns={"x": "V"},
        check=lambda form: seen.update(check=form.out.label),
    )
    def look_run(run, out: Level):
        run.emit(x=0.0)

    decl = look_run.__nanoapp__
    chosen = [Chosen("out", "out", None, "p:a", {}, None)]
    roles = roles_payload(
        decl.spec.roles,
        chosen,
        facts=lambda text: instrument_files.facts_of(wired, spec, "a"),
    )
    core = instrument_files.facts_of(wired, spec, "a")["label"]
    assert build_form(decl, {}, roles).out.label == core == "p · a — back gate"
    testing.start(look_run, roles={"out": (Probe(), "a")}).wait()
    assert seen["check"] is None  # the worker made none of its own
