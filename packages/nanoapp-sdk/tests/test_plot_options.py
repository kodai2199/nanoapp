"""The plot options set (M9.2): each keyword is checked at load and kept in the manifest."""

from __future__ import annotations

import tomllib

import pytest
from nanoapp_sdk import Plot, Ref, experiment
from nanoapp_sdk.tooling import manifest
from sdk_support import refused

COLUMNS = {"vg": "V", "ids": "A", "ig": "A", "rep": ""}


def declared(*plots):
    @experiment(name="Opts", columns=COLUMNS, plots=list(plots))
    def opts(run):
        pass

    return opts


def plot(**options):
    return Plot("vg", "ids", **options)


def refused_with(*words, **options):
    message = refused(lambda: declared(plot(**options)))
    for word in words:
        assert word in message
    return message


def test_y2_must_be_a_column():
    refused_with("y2", "'nope'", y2="nope")


def test_y2_cannot_also_be_in_y():
    refused_with("y2", "'ids'", y2="ids")


@pytest.mark.parametrize("last", [1, 0, -5, 2.5, "9", True])
def test_last_is_an_int_of_two_or_more(last):
    refused_with("last", repr(last), last=last)


@pytest.mark.parametrize(
    "key, value",
    [
        ("y_range", (1,)),
        ("y_range", (2, 1)),
        ("y_range", (1, 1)),
        ("y_range", (0, float("inf"))),
        ("x_range", (0, float("nan"))),
        ("x_range", "ab"),
        ("y_range", (True, 3)),
    ],
)
def test_a_range_is_two_finite_numbers_low_below_high(key, value):
    refused_with(key, repr(value), **{key: value})


def test_a_range_on_a_log_axis_is_above_zero():
    refused_with("y_range", "(0, 5)", y_range=(0, 5), log_y=True)
    refused_with("x_range", "(-1, 5)", x_range=(-1, 5), log_x=True)
    assert declared(plot(y_range=(0, 5)))


def test_y2_range_needs_a_y2():
    refused_with("y2_range", y2_range=(0, 1))


def test_style_is_one_of_three():
    refused_with("style", "'dots'", style="dots")
    for style in ("line", "points", "both"):
        assert declared(plot(style=style))


def test_a_colour_name_is_one_of_the_six():
    message = refused_with("colors", "'pink'", colors={"ids": "pink"})
    for name in ("blue", "green", "red", "orange", "purple", "grey"):
        assert name in message


def test_a_colour_column_must_be_plotted():
    refused_with("colors", "'ig'", colors={"ig": "blue"})
    assert declared(plot(y2="ig", colors={"ig": "blue", "ids": "red"}))


def test_a_ref_has_exactly_one_of_x_and_y():
    refused_with("lines", "x=1, y=2", lines=[Ref(x=1, y=2)])
    refused_with("lines", "Ref(x=None, y=None", lines=[Ref()])
    refused_with("lines", "'a'", lines=[Ref(x="a")])
    refused_with("lines", "7", lines=[7])


def test_a_start_key_must_be_one_the_plot_shows():
    refused_with("start", "'last'", start={"last": True})
    refused_with("start", "'fit'", start={"fit": True})
    refused_with("start", "'zoom'", start={"zoom": True})
    refused_with("start", "'log_y'", start={"log_y": 1})
    assert declared(
        plot(last=5, y_range=(0, 1), start={"last": True, "fit": False, "log_y": True})
    )


def test_a_title_without_en_is_refused():
    for key in ("title", "x_title", "y_title", "y2_title"):
        refused_with(key, **{key: {"it": "Titolo"}, "y2": "ig"})
    assert declared(plot(title={"en": "Gate", "it": "Gate"}, x_title="V"))


def test_a_valid_plot_with_every_option_loads():
    assert declared(
        Plot(
            "vg",
            "ids",
            y2="ig",
            by="rep",
            last=300,
            title="Gate",
            y2_title={"en": "i_g"},
            x_range=(-5, 5),
            style="both",
            colors={"ids": "blue", "ig": "green"},
            lines=[Ref(y=0), Ref(x=1.5, label="V_th")],
            start={"last": True},
        )
    )


FULL = Plot(
    "vg",
    "ids",
    y2="ig",
    last=300,
    title="Gate",
    x_title={"en": "Point", "it": "Punto"},
    y_range=(-5, 5),
    style="points",
    colors={"ids": "blue"},
    lines=[Ref(y=0), Ref(x=1.5, label="V_th")],
    start={"last": True},
)


def test_options_round_trip_in_manifest():
    block = manifest.block_of("m:opts", declared(FULL))
    assert block["plots"] == [
        {
            "x": "vg",
            "y": "ids",
            "y2": "ig",
            "last": 300,
            "title": "Gate",
            "x_title": {"en": "Point", "it": "Punto"},
            "y_range": [-5, 5],
            "style": "points",
            "colors": {"ids": "blue"},
            "lines": [{"y": 0}, {"x": 1.5, "label": "V_th"}],
            "start": {"last": True},
        }
    ]
    text = manifest.render([block])
    assert (
        tomllib.loads(text)["tool"]["nanoapp"]["declared"][0]["plots"] == block["plots"]
    )


def test_unset_options_not_written():
    block = manifest.block_of("m:opts", declared(plot(), plot(style="both")))
    assert block["plots"] == [
        ["vg", "ids"],
        {"x": "vg", "y": "ids", "style": "both"},
    ]


def test_a_plot_with_options_is_not_a_duplicate_of_the_plain_pair():
    assert len(declared(("vg", "ids"), plot(style="both")).__nanoapp__.spec.plots) == 2
    assert hash(FULL) == hash(FULL)


def test_no_y2_means_no_column_none():
    message = refused_with("colors", colors={None: "blue"})
    assert "(ids); got" in message
    assert "(ids)" in refused_with("colors", colors={"ig": "blue"})


@pytest.mark.parametrize(
    "options",
    [
        {"y2": "rep", "by": "rep"},
        {"y2": "ig", "leg": "ig"},
        {"y2": []},
        {"y2": ["ig", "ig"]},
        {"y2": ["ig", "nope"]},
        {"y2": [["ig"]]},
    ],
)
def test_y2_is_distinct_plotted_columns(options):
    refused_with("y2", **options)


def test_y2_title_and_range_need_a_real_y2():
    refused_with("y2_title", y2_title="Ig")
    refused_with("y2_title", "needs y2", y2_title="Ig")
    refused_with("y2_range", "needs y2", y2_range=(0, 1))
    refused_with("y2", y2=[], y2_title="Ig")
    assert declared(plot(y2=["ig"], y2_title="Ig"))


@pytest.mark.parametrize(
    "key, value",
    [
        ("lines", None),
        ("lines", Ref(y=0)),
        ("colors", [("ids", "blue")]),
        ("start", [("log_y", True)]),
        ("y_range", (0, 10**400)),
    ],
)
def test_wrong_container_types_are_declaration_errors(key, value):
    refused_with(key, **{key: value})


def test_a_ref_must_be_finite():
    for value in (float("inf"), float("nan"), 10**400):
        refused_with("lines", lines=[Ref(y=value)])


def test_titles_are_not_blank():
    for blank in ("", {"en": ""}):
        refused_with("title", title=blank)
    refused_with("lines label", lines=[Ref(y=0, label={"it": "Soglia"})])
    refused_with("lines label", lines=[Ref(y=0, label="")])


def test_y2_as_a_list_round_trips():
    block = manifest.block_of("m:opts", declared(plot(y2=["ig", "rep"])))
    assert block["plots"][0]["y2"] == ["ig", "rep"]
    text = manifest.render([block])
    assert (
        tomllib.loads(text)["tool"]["nanoapp"]["declared"][0]["plots"] == block["plots"]
    )
