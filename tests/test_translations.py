"""`scripts/translations.py --check` passes on the repository: the .ts files and the .qm files are current."""

import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "translations.py"


def tools_found() -> bool:
    return all(
        (Path(sys.executable).parent / name).is_file() or shutil.which(name)
        for name in ("pyside6-lupdate", "pyside6-lrelease")
    )


def test_the_translation_files_are_current() -> None:
    if not tools_found():
        pytest.skip("pyside6-lupdate or pyside6-lrelease not found")
    done = subprocess.run(
        [sys.executable, str(SCRIPT), "--check"],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert done.returncode == 0, done.stderr


def test_adding_a_channel_is_worded_with_the_kind_after_a_colon() -> None:
    """ "Add a %1" takes the kind's label, which keeps its own capitals: Italian says it after a colon."""
    text = (REPO / "src" / "nanoapp" / "i18n" / "app_it.ts").read_text("utf-8")
    assert "<translation>Aggiungi: %1</translation>" in text
    assert "<translation>Aggiungi %1</translation>" not in text


SECOND_PERSON = re.compile(
    r"\b(tu|ti|tuo|tua|tuoi|tue|puoi|vuoi|devi|hai)\b", re.IGNORECASE
)


def italian_translations() -> list[str]:
    root = ET.parse(REPO / "src" / "nanoapp" / "i18n" / "app_it.ts").getroot()
    return [
        text
        for translation in root.iter("translation")
        for text in [translation.text or "", *(f.text or "" for f in translation)]
        if text
    ]


def test_the_italian_register_is_impersonal() -> None:
    """Italian texts never address the user as tu: infinitive for instructions, si for descriptions."""
    found = [text for text in italian_translations() if SECOND_PERSON.search(text)]
    assert found == []
