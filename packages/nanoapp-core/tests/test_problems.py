"""The catalog says every code in both languages, and its fill-in does what the sentences need."""

import ast
import string
import tomllib
from pathlib import Path

import pytest
from nanoapp_core import problems
from nanoapp_core.problems import CODES, LANGUAGES, reason_text, sentence, words
from nanoapp_sdk.problem import Problem

CATALOG = tomllib.loads(
    Path(problems.__file__).with_name("problems.toml").read_text(encoding="utf-8")
)


def templates(entry: dict, language: str) -> dict[str, str]:
    """The sentences of one language of an entry, by variant ("" for a plain one)."""
    text = entry[language]
    return {"": text} if isinstance(text, str) else dict(text)


def fields_of(template: str) -> list[tuple[str, str]]:
    return [
        (name, spec)
        for _, name, spec, _ in string.Formatter().parse(template)
        if name is not None
    ]


def dummy(spec: str) -> object:
    if spec.endswith("f") or spec == "short":
        return 1.5
    if spec == "shorts":
        return [1.5, 2.5]
    return ["a", "b"] if spec in ("list", "lines", "systems") else "x"


@pytest.mark.parametrize("code", sorted(CODES))
def test_an_entry_has_both_languages_with_the_same_facts(code: str) -> None:
    entry = CATALOG[code]
    assert set(entry) <= {"by", *LANGUAGES, *(f"short_{one}" for one in LANGUAGES)}
    assert ("short_en" in entry) == ("short_it" in entry)
    assert all(language in entry for language in LANGUAGES)
    en, it = (templates(entry, language) for language in LANGUAGES)
    assert en.keys() == it.keys()
    assert ("by" in entry) == (set(en) != {""})
    for variant in en:
        assert {n for n, _ in fields_of(en[variant])} == {
            n for n, _ in fields_of(it[variant])
        }, f"{code} {variant}: the two languages use other facts"


@pytest.mark.parametrize("code", sorted(CODES))
def test_every_variant_of_an_entry_can_be_said(code: str) -> None:
    entry = CATALOG[code]
    for language in LANGUAGES:
        for template in (
            *templates(entry, language).values(),
            *(
                templates(entry, f"short_{language}").values()
                if "short_en" in entry
                else ()
            ),
        ):
            facts = {name: dummy(spec) for name, spec in fields_of(template)}
            said = problems._Said(language).vformat(template, (), facts)
            assert said and "{" not in said


def test_a_sentence_fills_in_its_facts_in_each_language() -> None:
    problem = Problem("list-too-short", {"role": "sources", "have": 1, "min": 2})
    assert words(problem) == {
        "en": "sources needs at least 2 channels; the instruments give 1",
        "it": "sources richiede almeno 2 canali; gli strumenti ne danno 1",
    }
    assert sentence(problem) == words(problem)["en"]


def test_a_fact_that_is_none_or_missing_is_a_mark_not_a_crash() -> None:
    problem = Problem("above-max", {"max": None, "unit": "V"})
    assert "?" in sentence(problem)
    assert "?" in sentence(Problem("above-max", {"unit": "V"}))


def test_a_variant_is_picked_by_its_fact() -> None:
    kept = Problem(
        "kept", {"role": "gate", "channel": "smu:a", "value": 1.25, "unit": "V"}
    )
    assert (
        sentence(kept)
        == "gate is kept on at 1.250 V: zero it on the instruments first."
    )
    unknown = Problem("kept", {"role": "gate", "channel": "smu:a", "value": None})
    assert sentence(unknown) == "gate is kept on: zero it on the instruments first."
    assert sentence(Problem("run-active")) == "A run is going"
    assert sentence(Problem("run-active", {"experiment": "iv"})) == "A run is going: iv"


def test_a_problem_inside_a_fact_is_said_in_the_language_asked() -> None:
    cause = Problem("manifest", {"detail": "bad"}).to_json()
    problem = Problem("plugin-unusable", {"plugin": "p", "cause": cause})
    assert words(problem)["en"] == (
        "The plugin “p” cannot be used: Its manifest cannot be read. "
        "The manifest reader says: “bad”"
    )
    assert words(problem)["it"].startswith(
        "Il plugin “p” non si può usare: Il manifesto"
    )


def test_the_authors_words_are_said_in_the_language_asked() -> None:
    problem = Problem(
        "driver-said", {"detail": {"en": "No cable", "it": "Manca il cavo"}}
    )
    assert words(problem) == {
        "en": "The plugin says: “No cable”",
        "it": "Il plugin riporta: “Manca il cavo”",
    }


def test_a_code_the_catalog_lacks_is_an_error() -> None:
    with pytest.raises(KeyError):
        sentence(Problem("no-such-code"))


def test_a_reason_is_a_problem_or_the_text_it_already_is() -> None:
    assert reason_text("Interrupted before the run.") == "Interrupted before the run."
    assert reason_text(Problem("zeroing")) == sentence(Problem("zeroing"))


# the catalog and the code that builds problems agree: found by reading the sources, so a new
# `Problem("code", {...})` with no entry, a placeholder nobody gives or an entry nobody uses
# fails here


def _sources() -> list[Path]:
    packages = Path(__file__).parents[2]
    return sorted(
        [*packages.glob("*/src/**/*.py"), *packages.parent.glob("src/**/*.py")]
    )


def _constructions() -> dict[str, list[set[str] | None]]:
    """Each literal code of a `Problem("code", {...})`: the fact names of every construction
    (None when the facts are not a plain dict literal)."""
    found: dict[str, list[set[str] | None]] = {}
    for path in _sources():
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (
                isinstance(node, ast.Call)
                and getattr(node.func, "id", getattr(node.func, "attr", ""))
                == "Problem"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                continue
            facts = node.args[1] if len(node.args) > 1 else None
            if facts is None:
                names: set[str] | None = set()
            elif isinstance(facts, ast.Dict) and all(
                isinstance(key, ast.Constant) for key in facts.keys
            ):
                names = {key.value for key in facts.keys}
            else:
                names = None
            found.setdefault(node.args[0].value, []).append(names)
    return found


def _strings() -> set[str]:
    return {
        node.value
        for path in _sources()
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }


def test_every_code_the_sources_build_has_an_english_and_an_italian_entry() -> None:
    missing = set(_constructions()) - CODES
    assert not missing, f"codes built with no entry in problems.toml: {sorted(missing)}"


def test_every_placeholder_is_a_fact_the_constructions_give() -> None:
    wrong = {}
    for code, given in _constructions().items():
        if code not in CATALOG or None in given:
            continue  # facts built elsewhere (a variable, a spread) cannot be read here
        asked = {
            name.split(".")[0].split("[")[0]
            for language in LANGUAGES
            for template in templates(CATALOG[code], language).values()
            for name, _ in fields_of(template)
        }
        left = asked - set().union(*given)
        if left:
            wrong[code] = sorted(left)
    assert not wrong, f"placeholders no construction gives: {wrong}"


def test_no_entry_is_unused() -> None:
    unused = CODES - _strings()
    assert not unused, f"entries no source names: {sorted(unused)}"


@pytest.mark.parametrize(
    ("size", "limit_kb", "en", "it"),
    [
        (14_100_000, 10_240, "pulses.csv is 14 MB, over the 10 MB limit", "pulses.csv pesa 14 MB, oltre il limite di 10 MB"),
        (2048, 1, "pulses.csv is 2 kB, over the 1 kB limit", "pulses.csv pesa 2 kB, oltre il limite di 1 kB"),
        (10_500_000, 10_240, "pulses.csv is 11 MB, over the 10 MB limit", "pulses.csv pesa 11 MB, oltre il limite di 10 MB"),
    ],
)  # fmt: skip
def test_a_file_too_large_says_its_name_its_size_and_the_limit(
    size, limit_kb, en, it
) -> None:
    said = words(
        Problem("too-large", {"name": "pulses.csv", "size": size, "max_kb": limit_kb})
    )
    assert said == {"en": en, "it": it}


def test_a_missing_file_names_the_field_in_each_language() -> None:
    label = {"en": "Pulse file", "it": "File degli impulsi"}
    assert words(Problem("missing-file", {"label": label})) == {
        "en": "Choose a file for \u201cPulse file\u201d",
        "it": "Scegliere un file per \u201cFile degli impulsi\u201d",
    }


def test_a_size_that_rounds_up_to_1024_kb_reads_1_mb() -> None:
    said = words(
        Problem("too-large", {"name": "a.csv", "size": 1023 * 1024 + 5, "max_kb": 512})
    )
    assert said["en"] == "a.csv is 1 MB, over the 512 kB limit"


def test_the_sdk_and_the_catalog_say_a_file_refusal_alike() -> None:
    from nanoapp_sdk.spec import ParamSpec
    from nanoapp_sdk.values import sentence

    spec = ParamSpec(
        name="f", type="file", label={"en": "Pulse file", "it": "File"}, max_kb=512
    )
    missing = Problem("missing-file", {"label": spec.label})
    assert sentence(spec, None, missing) == words(missing)["en"]
    big = Problem(
        "too-large", {"name": "p.csv", "size": 3 * 1024 * 1024, "max_kb": 512}
    )
    assert sentence(spec, None, big) == words(big)["en"]
