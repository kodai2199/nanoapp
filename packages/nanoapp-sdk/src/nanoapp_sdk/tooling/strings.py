"""``strings.toml``: the translations of a plugin's texts, next to its ``pyproject.toml``.

Shape: ``[<language>."<entry>"]`` holds, for one declaration, ``name``, ``params.<argument>``
(a text is the label; a table gives ``label``, ``help`` and ``choices.<value>``),
``columns.<column>``, ``roles.<role>`` (a text, or ``label`` and ``help``) and
``headings.<heading>`` (the heading named by its default-language text). ``sync`` merges the table
into the manifest as the per-language texts it already carries. The default language's
texts may stay in the declaration; the table holds the others.
"""

from __future__ import annotations

import difflib
import re
import tomllib
from pathlib import Path

from nanoapp_sdk._text import DEFAULT_LANGUAGE, plain, readable
from nanoapp_sdk.declare.params import _choice_key
from nanoapp_sdk.spec import ManifestError

__all__ = ["FILE", "merge", "read", "translated"]

FILE = "strings.toml"
_KEYS = ("name", "params", "columns", "roles", "headings")
_PARAM_KEYS = ("label", "help", "choices")
_ROLE_KEYS = ("label", "help")
# where a parameter block keeps a key `describe` writes after the ones a translation adds
_LANGUAGE = re.compile(r"[a-z]{2}")
# what to tell, by what tomllib says: a closing quote or bracket forgotten is the usual slip
_HINTS = (
    ("Illegal character '\\n'", '; a text is missing its closing quote (")'),
    ("Expected ']'", "; a table header needs its closing ']'"),
    ("Expected '='", "; a key needs '=' and a text, for example name = \"...\""),
    ("Invalid value", '; write a text between double quotes ("...")'),
    ("Cannot declare", "; the same table or key is written twice"),
    ("Expected newline", '; one setting per line; look for a stray quote (")'),
)
_AFTER = {
    "help": ("heading", "folded", "when", "remember"),
    "label": ("help", "heading"),
}


def read(folder) -> dict:
    """The table in ``folder/strings.toml`` (empty when there is none); ``ManifestError``
    when it cannot be read."""
    path = Path(folder) / FILE
    try:
        text = path.read_bytes().decode("utf-8-sig")
        return tomllib.loads(text)
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError) as error:
        raise ManifestError(f"{path}: cannot read UTF-8 ({error})") from None
    except tomllib.TOMLDecodeError as error:
        raise ManifestError(_syntax(path, text, error)) from None


def _syntax(path: Path, text: str, error: tomllib.TOMLDecodeError) -> str:
    """The sentence for a TOML syntax error: file and line, the line itself, and, for the
    common slips, what to write instead."""
    message = str(error)
    found = re.search(r"\(at line (\d+), column (\d+)\)", message)
    reason = message[: found.start()].strip() if found else message
    if not found:
        return f"{path}: {reason}"
    number = int(found.group(1))
    lines = text.splitlines()
    shown = lines[number - 1].strip() if number <= len(lines) else ""
    hint = next((hint for key, hint in _HINTS if key in reason), "")
    return f"{path}:{number}: {reason}" + (f" in `{shown}`" if shown else "") + hint


def _check_language(lang: str, path: Path) -> None:
    """``ManifestError`` unless `lang` is a lowercase two-letter language code."""
    if _LANGUAGE.fullmatch(lang):
        return
    code = re.split(r"[_-]", lang, maxsplit=1)[0].lower()
    if _LANGUAGE.fullmatch(code):
        fix = f"write '{code}'"
    else:
        fix = "a language is its two-letter lowercase code, such as 'it'"
    raise ManifestError(f"{path}: '{lang}': {fix}")


def merge(blocks: list, table: dict, folder) -> list:
    """``blocks`` (the ``declared`` blocks) with the table's texts in them, the same list.

    ``ManifestError`` for a key that names nothing declared (with the nearest name), or a
    text given both in the declaration and in the table.
    """
    path = Path(folder) / FILE
    by_entry = {block["entry"]: block for block in blocks}
    # the default language first: a translation needs its text to translate
    for lang in sorted(table, key=lambda code: code != DEFAULT_LANGUAGE):
        _check_language(lang, path)
        declarations = table[lang]
        if not isinstance(declarations, dict):
            raise ManifestError(
                f'{path}: "{lang}" must hold one table per declaration, '
                f'for example [{lang}."demo:measure"]'
            )
        for entry, texts in declarations.items():
            where = f'{path}: [{lang}."{entry}"]'
            block = by_entry.get(entry)
            if block is None:
                raise ManifestError(
                    f"{where} {_nearest(entry, by_entry, 'declaration')}"
                )
            if not isinstance(texts, dict):
                raise ManifestError(f"{where} must be a table of texts")
            _declaration(block, lang, texts, where)
    return blocks


def translated(block: dict, folder) -> dict:
    """One ``declared`` block with the table's texts for its declaration in it (what a worker,
    which holds one declaration, answers to ``describe``)."""
    entry = block["entry"]
    mine = {
        lang: {entry: declarations[entry]}
        for lang, declarations in read(folder).items()
        if isinstance(declarations, dict) and entry in declarations
    }
    return merge([block], mine, folder)[0]


def _declaration(block: dict, lang: str, texts: dict, where: str) -> None:
    for key in texts:
        if key not in _KEYS:
            raise ManifestError(f"{where}: {_nearest(key, _KEYS, 'key')}")
    if "name" in texts:
        _put(block, "name", lang, texts["name"], None, f"{where} name")
    parameters = [
        *block.get("parameters", ()),
        *(p for role in block.get("roles", ()) for p in role.get("settings", ())),
    ]
    for argument, value in _table(texts, "params", where).items():
        found = _find(block.get("parameters", ()), argument, "params", where)
        label, help_, choices = _param_texts(value, f"{where} params.{argument}")
        what = f"{where} params.{argument}"
        _put(found, "label", lang, label, readable(argument), f"{what}.label")
        _put(found, "help", lang, help_, None, f"{what}.help")
        keys = [_choice_key(c) for c in found.get("choices", ())]
        for choice, text in choices.items():
            if not keys:
                raise ManifestError(f"{what}: '{argument}' has no choices")
            if choice not in keys:
                raise ManifestError(f"{what}: {_nearest(choice, keys, 'choice')}")
            labels = found.setdefault("choice_labels", {})
            _put(labels, choice, lang, text, choice, f"{what}.choices.{choice}")
    for column, text in _table(texts, "columns", where).items():
        found = _find(block.get("columns", ()), column, "columns", where)
        _put(
            found,
            "label",
            lang,
            _text(text, f"{where} columns.{column}"),
            readable(column),
            f"{where} columns.{column}",
        )
    for role, value in _table(texts, "roles", where).items():
        found = _find(block.get("roles", ()), role, "roles", where)
        what = f"{where} roles.{role}"
        if isinstance(value, dict):
            _only(value, _ROLE_KEYS, what)
        else:
            value = {"label": value}
        for key in _ROLE_KEYS:
            if key in value:
                _put(
                    found,
                    key,
                    lang,
                    _text(value[key], f"{what}.{key}"),
                    None,
                    f"{what}.{key}",
                )
    headings = {plain(p["heading"]): p for p in parameters if "heading" in p}
    for name, text in _table(texts, "headings", where).items():
        if name not in headings:
            raise ManifestError(
                f"{where} headings: {_nearest(name, headings, 'heading')}"
            )
        at = f"{where} headings.{name}"
        text = _text(text, at)
        for parameter in parameters:
            if "heading" in parameter and plain(parameter["heading"]) == name:
                _put(parameter, "heading", lang, text, None, at)


def _table(texts: dict, key: str, where: str) -> dict:
    value = texts.get(key, {})
    if not isinstance(value, dict):
        raise ManifestError(f"{where} {key} must be a table")
    return value


def _find(items, name: str, key: str, where: str) -> dict:
    found = next((item for item in items if item["name"] == name), None)
    if found is None:
        raise ManifestError(
            f"{where} {key}: {_nearest(name, [i['name'] for i in items], key[:-1])}"
        )
    return found


def _param_texts(value, what: str) -> tuple:
    if not isinstance(value, dict):
        return _text(value, what), None, {}
    _only(value, _PARAM_KEYS, what)
    label = _text(value["label"], f"{what}.label") if "label" in value else None
    help_ = _text(value["help"], f"{what}.help") if "help" in value else None
    choices = value.get("choices", {})
    if not isinstance(choices, dict):
        raise ManifestError(f"{what}.choices must be a table of texts")
    return (
        label,
        help_,
        {k: _text(v, f"{what}.choices.{k}") for k, v in choices.items()},
    )


def _only(value: dict, allowed: tuple, what: str) -> None:
    for key in value:
        if key not in allowed:
            raise ManifestError(f"{what}: {_nearest(key, allowed, 'key')}")


def _text(value, what: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ManifestError(f"{what} must be non-empty text; got {value!r}")
    return value


def _put(holder: dict, key: str, lang: str, text, default, what: str) -> None:
    """``holder[key]`` gets ``text`` in ``lang``; ``default`` is the default-language text
    the declaration gives when its author wrote none (so it is not given twice)."""
    if text is None:
        return
    current = holder.get(key)
    if isinstance(current, dict):
        if lang in current:
            raise ManifestError(_twice(what, lang))
        holder[key] = {**current, lang: text}
        return
    if lang == DEFAULT_LANGUAGE:
        if current is not None and current != default:
            raise ManifestError(_twice(what, lang))
        _set(holder, key, text)
        return
    base = default if current is None else current
    if base is None:
        raise ManifestError(
            f"{what}: no '{DEFAULT_LANGUAGE}' text to translate; write it in the "
            "declaration, or in the table under the default language"
        )
    _set(holder, key, {DEFAULT_LANGUAGE: base, lang: text})


def _set(holder: dict, key: str, value) -> None:
    """``holder[key] = value``; a key that is new goes before the keys `describe` writes
    after it, so that a translation does not change the order of a block."""
    later = _AFTER.get(key, ())
    if key in holder or not any(k in holder for k in later):
        holder[key] = value
        return
    items = list(holder.items())
    holder.clear()
    for name, kept in items:
        if name in later and key not in holder:
            holder[key] = value
        holder[name] = kept


def _twice(what: str, lang: str) -> str:
    return (
        f"{what}: the '{lang}' text is written both in the declaration and in "
        f"{FILE}; keep one"
    )


def _nearest(name: str, names, what: str) -> str:
    """``'x' names nothing declared`` with the nearest of ``names``, or all of them."""
    names = [str(n) for n in names]
    near = difflib.get_close_matches(name, names, n=1)
    if near:
        return f"'{name}' names nothing declared; the nearest {what} is '{near[0]}'"
    return (
        f"'{name}' names nothing declared; the {what}s are {', '.join(names) or 'none'}"
    )
