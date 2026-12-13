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
        "en": "sources needs at least 2 channels; the bench gives 1",
        "it": "sources richiede almeno 2 canali; il banco di misura ne dà 1",
    }
    assert sentence(problem) == words(problem)["en"]


def test_a_level_that_is_not_known_is_left_out_of_the_sentence() -> None:
    """A lost channel has no level to say: the number goes, the sentence stays."""
    with_level = words(Problem("below-output", {"value": 6.0}))
    assert with_level["en"].endswith("(6).")
    without = words(Problem("below-output", {"value": None}))
    assert without == {
        "en": "Below what the channel is at now.",
        "it": "Sotto il valore attuale del canale.",
    }
    assert words(Problem("below-output")) == without


def test_a_fact_that_is_none_or_missing_is_a_mark_not_a_crash() -> None:
    problem = Problem("above-max", {"max": None, "unit": "V"})
    assert "?" in sentence(problem)
    assert "?" in sentence(Problem("above-max", {"unit": "V"}))


def test_a_list_of_names_is_said_with_commas() -> None:
    problem = Problem(
        "many-entries", {"plugin": "p", "kind": "experiment", "refs": ["a", "b", "c"]}
    )
    assert words(problem)["en"].endswith("a, b, c.")
    assert words(problem)["it"].endswith("a, b, c.")


def test_a_variant_is_picked_by_its_fact() -> None:
    kept = Problem(
        "kept", {"role": "gate", "channel": "smu:a", "value": 1.25, "unit": "V"}
    )
    assert sentence(kept) == "gate is kept on at 1.250 V: zero it on the bench first."
    unknown = Problem("kept", {"role": "gate", "channel": "smu:a", "value": None})
    assert sentence(unknown) == "gate is kept on: zero it on the bench first."
    assert sentence(Problem("run-active")) == "A run is going"
    assert sentence(Problem("run-active", {"experiment": "iv"})) == "A run is going: iv"


def test_a_trash_that_stopped_part_way_says_how_many_went_in_both_languages() -> None:
    partial = Problem("trash-partial", {"moved": 2, "left": 1, "reason": "no bin"})
    said = words(partial)
    assert "no bin" in said["en"] and "moved to the trash: 2" in said["en"]
    assert "left where they were: 1" in said["en"]
    assert "no bin" in said["it"] and "nel cestino: 2" in said["it"]
    assert "rimaste dov’erano: 1" in said["it"]
    assert "nothing" not in said["en"].lower()  # something was removed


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
