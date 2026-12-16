"""A label's subscripts: ``V_ds`` on screen, in a picture and plain."""

import pytest
from nanoapp_core import quantity


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("V_ds", "V<sub>ds</sub>"),
        ("Drain voltage V_ds (V)", "Drain voltage V<sub>ds</sub> (V)"),
        ("i_g = 1 V", "i<sub>g</sub> = 1 V"),
        ("V_g1 (V)", "V<sub>g1</sub> (V)"),
        ("a < b & V_s", "a &lt; b &amp; V<sub>s</sub>"),
        ("<b>V_g</b>", "&lt;b&gt;V<sub>g</sub>&lt;/b&gt;"),
        ("no subscript", "no subscript"),
    ],
)
def test_the_underscore_takes_the_letters_and_digits_after_it(text, shown):
    assert quantity.html(text) == shown


@pytest.mark.parametrize(
    ("text", "plain"),
    [
        ("V_ds", "Vds"),
        ("V_", "V"),
        ("V__g", "Vg"),
        ("_ x", " x"),
        ("i_g, i_ds", "ig, ids"),
    ],
)
def test_plain_writes_the_letters_and_never_an_underscore(text, plain):
    assert quantity.plain(text) == plain
    assert "_" not in quantity.html(text)


def test_a_subscript_stops_at_the_first_other_character():
    assert quantity.parts("V_ds-x_ab") == [
        ("V", False),
        ("ds", True),
        ("-x", False),
        ("ab", True),
    ]


def test_mathtext_draws_an_upright_subscript_and_keeps_dollars_literal():
    assert quantity.mathtext("V_ds [V]") == r"V$_\mathregular{ds}$ [V]"
    assert quantity.mathtext("5 $ V_g") == "5 \\$ V$_\\mathregular{g}$"
