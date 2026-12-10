"""M6.4 fix 3: a File name must be one every system can save."""

import pytest

from nanoapp_sdk import File, ParameterError


@pytest.mark.parametrize(
    "name",
    [
        "CON",
        "con.csv",
        "Prn.txt",
        "AUX",
        "nul.tar.gz",
        "COM1",
        "com9.csv",
        "LPT1.csv",
        "lpt9",
        "a<b.csv",
        "a>b.csv",
        "a:b.csv",
        'a"b.csv',
        "a|b.csv",
        "a?b.csv",
        "a*b.csv",
        "a\x00b.csv",
        "a\tb.csv",
        "v.csv.",
        "v.csv ",
        "v ",
    ],
)
def test_names_a_system_cannot_save_are_refused(name):
    with pytest.raises(ParameterError, match="file name"):
        File(name, b"1")


@pytest.mark.parametrize(
    "name", ["v.csv", "console.csv", "com10.csv", "COM.csv", "lpt0.csv", "a b.csv"]
)
def test_ordinary_names_are_kept(name):
    assert File(name, b"1").name == name
