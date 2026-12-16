"""`scripts/translations.py --check` passes on the repository: the .ts files and the .qm files are current."""

import re
import shutil
import subprocess
import sys
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent.parent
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


def test_an_italian_count_keeps_its_number_with_its_noun() -> None:
    """A number and the word after it never part at a line end: a non-breaking space joins them."""
    found = [text for text in italian_translations() if re.search(r"%n [^\W\d_]", text)]
    assert found == []


def test_the_temperature_limits_have_their_italian_words() -> None:
    root = ET.parse(REPO / "src" / "nanoapp" / "i18n" / "app_it.ts").getroot()
    found = {
        m.findtext("source"): m.findtext("translation") for m in root.iter("message")
    }
    assert found["Maximum temperature"] == "Temperatura massima"
    assert found["Maximum rate"] == "Velocità massima"


def test_the_italian_register_is_impersonal() -> None:
    """Italian texts never address the user as tu: infinitive for instructions, si for descriptions."""
    found = [text for text in italian_translations() if SECOND_PERSON.search(text)]
    assert found == []


CATALOG = REPO / "packages" / "nanoapp-core" / "src" / "nanoapp_core" / "problems.toml"


def catalog_italian() -> dict[str, str]:
    """Every Italian sentence of the problem catalog, by code (and variant)."""
    found = {}
    for code, entry in tomllib.loads(CATALOG.read_text("utf-8")).items():
        text = entry["it"]
        for variant, sentence in (
            {"": text} if isinstance(text, str) else text
        ).items():
            found[f"{code} {variant}".strip()] = sentence
    return found


def test_the_italian_register_is_impersonal_in_the_problem_catalog() -> None:
    found = [
        code for code, text in catalog_italian().items() if SECOND_PERSON.search(text)
    ]
    assert found == []


def test_the_italian_problem_catalog_uses_the_typographic_quotes_and_apostrophe() -> (
    None
):
    """“ ” for a quoted name, ’ for an apostrophe: never the keyboard's " or '."""
    found = [
        code for code, text in catalog_italian().items() if re.search(r"[\"'«»]", text)
    ]
    assert found == []


# A placeholder that opens a sentence is a name the plugin or user chose, of any gender: an adjective or
# participle right after it ("Frequenza non è valido") cannot agree. A noun before it ("Canale %1 lasciato
# acceso") says what agrees.
AGREES_WITH_PLACEHOLDER = re.compile(
    r"(?:^|[.:;] )%\d (?:non )?(?:(?:è|sono) )?(?!stat[oaie]\b)"
    r"\w*(?:ato|ata|ati|ate|uto|uta|ito|ita|so|sa|bile|valido|valida)\b"
)


@pytest.mark.parametrize(
    "text",
    [
        "%1 non è valido",
        "%1 è lasciato acceso a %2",
        "%1 lasciato acceso",
        "%1 non connesso",
        "%1 non raggiungibile",
        "Fermato. %1 è simulato",
    ],
)
def test_the_gendered_wordings_are_what_the_check_catches(text: str) -> None:
    assert AGREES_WITH_PLACEHOLDER.search(text)


@pytest.mark.parametrize(
    "text",
    [
        "%1: valore non valido",
        "Il canale %1 è lasciato acceso a %2",
        "Canale %1 lasciato acceso",
        "Nessuna connessione con %1",
        "%1 non è su questo PC",
        "%1 è un canale in un esperimento",
        "Il progetto è stato chiuso e la misura %1 è stata abbandonata.",
    ],
)
def test_the_neutral_wordings_pass_the_check(text: str) -> None:
    assert not AGREES_WITH_PLACEHOLDER.search(text)


def test_no_italian_text_agrees_an_adjective_with_a_placeholder() -> None:
    """A label may be feminine ("Frequenza", "Tensione di drain V_ds"): no "%1 non è valido"."""
    found = [
        text for text in italian_translations() if AGREES_WITH_PLACEHOLDER.search(text)
    ]
    assert found == []


def _messages(language: str) -> list[ET.Element]:
    """The live messages of `app_<language>.ts`: those Qt does not mark `vanished` or `obsolete`."""
    root = ET.parse(REPO / "src" / "nanoapp" / "i18n" / f"app_{language}.ts").getroot()
    return [
        message
        for message in root.iter("message")
        if message.find("translation").get("type") not in ("vanished", "obsolete")
    ]


def _forms(message: ET.Element) -> list[str]:
    translation = message.find("translation")
    forms = translation.findall("numerusform")
    return [form.text or "" for form in forms] or [translation.text or ""]


def test_every_italian_text_is_translated_in_every_plural_form() -> None:
    """What `--check` cannot see: it compares the files with the QML, not a message with its
    translation. An unfinished or empty Italian text, or a plural missing a form, shows English."""
    problems = []
    for message in _messages("it"):
        source = message.findtext("source")
        unfinished = message.find("translation").get("type") == "unfinished"
        plural = message.get("numerus") == "yes" or "%n" in source
        forms = _forms(message)
        if (
            unfinished
            or any(not form.strip() for form in forms)
            or (plural and len(forms) < 2)
        ):
            problems.append(source)
    assert problems == []


def test_an_english_plural_has_its_forms() -> None:
    problems = [
        message.findtext("source")
        for message in _messages("en")
        if "%n" in message.findtext("source")
        and (
            len(_forms(message)) < 2
            or any(not form.strip() for form in _forms(message))
        )
    ]
    assert problems == []
