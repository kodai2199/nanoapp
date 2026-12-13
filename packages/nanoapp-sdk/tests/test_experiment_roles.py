"""M6.4 F3, F4, F8: optional and list roles, their settings and at_end; F10 across the form."""

import typing

import pytest

from nanoapp_sdk import (
    DeclarationError,
    File,
    Param,
    Role,
    Roles,
    Settings,
    experiment,
    kinds,
)
from nanoapp_sdk.spec import RoleSpec
from nanoapp_sdk.spec import When


class DC(kinds.Kind):
    label = {"en": "DC source", "it": "Sorgente DC"}
    methods = ("set_level", "level")
    setting = ("level", "V", "set_level")
    level = "level"
    at_end = ("zero", "keep")


class Sine(kinds.Kind):
    methods = ("set_frequency",)
    at_end = ("keep",)


class Volt(kinds.Kind):
    methods = ("read",)


class Source(Settings):
    use: str = Param("fixed", choices=("fixed", "inner"))
    value: float = Param(0.0, unit="V", when=("use", "fixed"))


def refused(build):
    with pytest.raises(DeclarationError) as caught:
        build()
    return str(caught.value)


def test_a_required_role_is_one_with_no_options():
    @experiment(name="A", columns={"x": ""})
    def one(run, gate: kinds.SourceMeter):
        pass

    decl = one.__nanoapp__
    (role,) = decl.spec.roles
    assert isinstance(role, RoleSpec)
    assert (role.name, decl.kinds["gate"], role.shape) == (
        "gate",
        kinds.SourceMeter,
        "one",
    )
    assert (role.min, role.max, role.settings, role.label, role.help) == (
        0,
        None,
        (),
        None,
        None,
    )
    assert decl.at_end_of(role) == ("zero", "keep")


def test_a_role_is_read_by_name_and_kind():
    @experiment(name="A", columns={"x": ""})
    def one(run, gate: kinds.SourceMeter, meter: Volt | None = None):
        pass

    decl = one.__nanoapp__
    roles = decl.spec.roles
    assert [(r.name, decl.kinds[r.name]) for r in roles] == [
        ("gate", kinds.SourceMeter),
        ("meter", Volt),
    ]
    assert len({roles[0], roles[0]}) == 1


def test_an_optional_role_by_none_by_optional_and_by_role_options():
    @experiment(name="A", columns={"x": ""})
    def many(
        run,
        a: Volt | None = None,
        b: typing.Optional[Volt] = None,
        c: Volt | None = Role(label="Meter", help="Reads it.", at_end=("zero",)),
    ):
        pass

    decl = many.__nanoapp__
    a, b, c = decl.spec.roles
    assert (a.shape, decl.kinds["a"], b.shape, decl.kinds["b"], c.shape) == (
        "optional",
        Volt,
        "optional",
        Volt,
        "optional",
    )
    assert (c.label, c.help, decl.at_end_of(c)) == ("Meter", "Reads it.", ("zero",))
    assert decl.at_end_of(a) == ("zero",)


def test_a_list_role_carries_bounds_settings_and_at_end():
    @experiment(name="A", columns={"x": ""})
    def many(
        run,
        sources: list[DC] = Roles(
            min=1,
            max=6,
            each=Source,
            at_end=("keep", "zero"),
            label={"en": "Sources", "it": "Sorgenti"},
            help="Pick some.",
        ),
        free: list[Volt] = Roles(),
    ):
        pass

    decl = many.__nanoapp__
    sources, free = decl.spec.roles
    assert (sources.shape, decl.kinds["sources"], sources.min, sources.max) == (
        "list",
        DC,
        1,
        6,
    )
    assert sources.settings == tuple(Source.describe())
    assert decl.at_end_of(sources) == ("keep", "zero")
    assert sources.label == {"en": "Sources", "it": "Sorgenti"}
    assert sources.help == "Pick some."
    assert (free.min, free.max, free.settings, decl.at_end_of(free)) == (
        0,
        None,
        (),
        ("zero",),
    )


def test_a_required_role_may_take_role_options_and_stays_required():
    @experiment(name="A", columns={"x": ""})
    def one(run, gate: DC = Role(at_end=("keep",), each=Source)):
        pass

    decl = one.__nanoapp__
    (gate,) = decl.spec.roles
    assert (gate.shape, decl.at_end_of(gate)) == ("one", ("keep",))
    assert gate.settings == tuple(Source.describe())


def test_an_at_end_the_kind_does_not_allow_is_refused():
    @experiment(name="A", columns={"x": ""})
    def good(run, gate: Sine | None = Role(at_end=("keep",))):
        pass

    assert good.__nanoapp__.at_end_of(good.__nanoapp__.spec.roles[0]) == ("keep",)

    def build():
        @experiment(name="A", columns={"x": ""})
        def bad(run, gate: Sine | None = Role(at_end=("zero",))):
            pass

    message = refused(build)
    assert "gate" in message and "at_end" in message and "keep" in message


@pytest.mark.parametrize("ends", [(), ("bogus",), ("zero", "zero"), "zero"])
def test_a_wrong_at_end_is_refused(ends):
    def build():
        @experiment(name="A", columns={"x": ""})
        def bad(run, gate: DC = Role(at_end=ends)):
            pass

    message = refused(build)
    assert message.startswith("test_experiment_roles.py:")
    assert "gate" in message and "at_end" in message


def test_a_bare_list_is_refused_with_the_fix():
    def build():
        @experiment(name="A", columns={"x": ""})
        def bad(run, sources: list[DC]):
            pass

    message = refused(build)
    assert message.startswith("test_experiment_roles.py:")
    assert "sources: list[DC] = Roles(max=6)" in message


@pytest.mark.parametrize(
    ("source", "word"),
    [
        ("gate: DC = Roles()", "Roles"),
        ("gate: DC | None = Roles()", "Roles"),
        ("sources: list[DC] = Role()", "Role"),
        ("sources: list[DC | None] = Roles()", "sources"),
        ("sources: list[list[DC]] = Roles()", "sources"),
        ("sources: list[int] = Roles()", "sources"),
        ("sources: list[Source] = Roles()", "sources"),
        ("gate: int | None = None", "gate"),
        ("gate: DC | Volt = Role()", "gate"),
        ("gate: DC | None = 5", "gate"),
        ("gate: DC | None = Param(1.0)", "gate"),
        ("sources: list[DC] = []", "sources"),
        ("gate: DC = None", "gate"),
        ("gate: kinds.Kind | None = None", "gate"),
        ("sources: list[DC] = Roles(min=3, max=2)", "min"),
        ("sources: list[DC] = Roles(min=-1)", "min"),
        ("sources: list[DC] = Roles(max=0.5)", "max"),
        ("sources: list[DC] = Roles(min=True)", "min"),
        ("sources: list[DC] = Roles(each=int)", "each"),
        ("sources: list[DC] = Roles(each=Source())", "each"),
        ("sources: list[DC] = Roles(label=3)", "label"),
        ("sources: list[DC] = Roles(help=3)", "help"),
    ],
)
def test_every_wrong_role_is_refused_naming_the_argument(source, word):
    namespace = {
        "DC": DC,
        "Volt": Volt,
        "Role": Role,
        "Roles": Roles,
        "Param": Param,
        "Source": Source,
        "kinds": kinds,
        "experiment": experiment,
    }
    code = (
        '@experiment(name="A", columns={"x": ""})\n'
        f"def bad(run, {source}):\n    pass\n"
    )

    def build():
        exec(compile(code, "roles_bad.py", "exec"), namespace)

    message = refused(build)
    assert message.startswith("roles_bad.py:")
    assert word in message
    assert source.split(":")[0] in message


def test_role_classes_refuse_positional_arguments():
    with pytest.raises(TypeError):
        Role(Source)
    with pytest.raises(TypeError):
        Roles(1)


# --- F10 across the form ------------------------------------------------------------------


def test_a_when_naming_another_parameter_is_kept():
    @experiment(name="A", columns={"x": ""})
    def good(
        run,
        use: str = Param("fixed", choices=("fixed", "inner")),
        gain: int = Param(1, when=("use", "fixed")),
        scale: float = Param(1.0, when=("gain", [1, 2])),
    ):
        pass

    gain, scale = good.__nanoapp__.spec.parameters[1:]
    assert gain.when == When("use", ("fixed",))
    assert scale.when == When("gain", (1.0, 2.0))


@pytest.mark.parametrize(
    ("source", "word"),
    [
        ("a: int = Param(1, when=('nowhere', 1))", "nowhere"),
        ("a: int = Param(1, when=('a', 1))", "'a'"),
        (
            "f: File = Param(suffixes=('.csv',)), a: int = Param(1, when=('f', 1))",
            "File",
        ),
        (
            "m: str = Param('x', choices=('x', 'y')), a: int = Param(1, when=('m', 'z'))",
            "'z'",
        ),
        ("m: int = Param(1), a: int = Param(1, when=('m', 'one'))", "'one'"),
        (
            "a: int = Param(1, when=('b', 1)), b: int = Param(1, when=('a', 1))",
            "loop",
        ),
        (
            "a: int = Param(1, when=('c', 1)), b: int = Param(1, when=('a', 1)),"
            " c: int = Param(1, when=('b', 1))",
            "loop",
        ),
    ],
)
def test_a_when_that_cannot_hold_is_refused(source, word):
    namespace = {"Param": Param, "File": File, "experiment": experiment}
    code = (
        '@experiment(name="A", columns={"x": ""})\n'
        f"def bad(run, {source}):\n    pass\n"
    )

    def build():
        exec(compile(code, "when_bad.py", "exec"), namespace)

    message = refused(build)
    assert message.startswith("when_bad.py:")
    assert word in message


def test_in_name_may_not_name_a_file():
    def build():
        @experiment(name="A", columns={"x": ""}, in_name=("data",))
        def bad(run, data: File = Param(suffixes=(".csv",))):
            pass

    message = refused(build)
    assert "data" in message and "File" in message
