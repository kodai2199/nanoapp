"""Every `// lint-ok:` waiver in `Screens/` is needed and hides no visible text (M4.1, step 5).

The text rule (`qml_rules.untranslated`) skips the literals of a waived line. A waiver is needed when
the line has a literal the rule would report without it; on a line that also holds a `qsTr(` call, each
literal it waives is named in the comment, so a word that people read cannot hide behind a reason that
is a copy of the one next to it.
"""

from __future__ import annotations

import re
from pathlib import Path

from tests import qml_rules

SCREENS = (
    Path(__file__).resolve().parent.parent.parent
    / "src"
    / "nanoapp"
    / "qml"
    / "NanoApp"
    / "Screens"
)
WAIVER = re.compile(r"//[ \t]*lint-ok:[ \t]*(.*)$")


def waivers() -> list[tuple[Path, int, str, str]]:
    """(file, line number, line without the waiver, the reason) of every waiver in the screens."""
    found = []
    for path in sorted(SCREENS.glob("*.qml")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            match = WAIVER.search(line)
            if match:
                found.append((path, number, line[: match.start()], match.group(1)))
    return found


def waived_literals(path: Path, number: int) -> list[str]:
    """The literals the text rule would report on that line if its waiver were taken away."""
    lines = path.read_text(encoding="utf-8").splitlines()
    lines[number - 1] = WAIVER.sub("", lines[number - 1])
    return [
        raw
        for line, raw in qml_rules.untranslated("\n".join(lines) + "\n")
        if line == number
    ]


def test_there_are_waivers_to_check() -> None:
    assert waivers()


def test_every_waiver_hides_a_literal_the_rule_would_report() -> None:
    unneeded = [
        f"{path.name}:{number}"
        for path, number, _, _ in waivers()
        if not waived_literals(path, number)
    ]
    assert unneeded == [], f"waivers nothing needs: {unneeded}"


def test_a_waived_line_with_text_names_each_waived_literal_in_its_comment() -> None:
    unnamed = []
    for path, number, code, reason in waivers():
        if "qsTr(" not in code:
            continue
        for raw in waived_literals(path, number):
            if raw.strip("\"'") not in reason:
                unnamed.append(f"{path.name}:{number} {raw}")
    assert unnamed == [], (
        f"literals a waiver hides next to a qsTr but does not name: {unnamed}"
    )
