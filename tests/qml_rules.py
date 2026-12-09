"""Checks on the QML and Qt Linguist files, read as text (M4 spec, "How the look is kept honest").

Standard library only: no Qt import, no window. Three checks:

- no colour outside the theme (`colour_violations`);
- no untranslated text (`untranslated`);
- both languages complete, and the compiled files match their sources (`translation_problems`,
  `stale_qm`).

The reading is lexical, not a parse of QML. A small scanner finds the comments and the string literals
(three kinds of quotes); the checks then work on the text with comments blanked and string contents
masked, so a bracket or a `//` inside a string never confuses them. Both text checks fail closed: a
string with a letter in it is reported unless something says it is not for people to read. What each
check still does not see is listed in its docstring.
"""

import bisect
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import NamedTuple

REPO = Path(__file__).resolve().parent.parent
QML_DIR = REPO / "src" / "nanoapp" / "qml"
I18N_DIR = REPO / "src" / "nanoapp" / "i18n"
THEME_PART = "Theme"  # files with this folder in their path may name colours

# Property names whose string values are not shown to people. The one list to maintain.
# Free form: the whole value is exempt, whatever the string says.
FREE_FORM = frozenset(
    {
        "objectName",
        "cancelName",
        "submitName",
        "errorName",
        "headingName",
        "rowName",
        "textName",
        "source",
        "url",
        "folder",
        "fileName",
        "family",
        "styleName",
        "sequence",
        "sequences",
        "textRole",
        "valueRole",
        "roleName",
        "xUnit",
        "yUnit",
        "property",
        "properties",
    }
)
# Enum-like: a state, a role or a kind. Exempt only when the string looks like an identifier
# (`ENUM_VALUE`: lower-case letters, digits and hyphens, starting with a letter). So `state: "run"` is
# fine and `property string name: "Sample A"` or `ListElement { name: "Alice" }` is reported. The same
# rule holds for property declarations, ListElement roles, JS object keys and `x.state = "run"`.
# A custom state-like property (`mode`) is not listed on purpose: use an enum for it.
ENUM_LIKE = frozenset(
    {
        "name",
        "icon",
        "iconName",
        "variant",
        "kind",
        "tone",
        "tagTone",
        "status",
        "scheme",
        "role",
        "state",
        "type",
        "key",
        "level",
        "ending",
        "easing",
        "from",
        "to",
        "when",
    }
)
TECHNICAL_PROPERTIES = FREE_FORM | ENUM_LIKE
ENUM_VALUE = re.compile(r"[a-z][a-z0-9-]*")
# Dotted names that are shown to people although their last part is in TECHNICAL_PROPERTIES.
ALWAYS_TRANSLATED = frozenset({"Accessible.name", "Accessible.description"})
# Prefixes of dotted property names that hold colours, whatever the last part is called.
COLOUR_PREFIXES = ("palette.", "Material.", "Universal.")
COLOUR_PROPERTIES = frozenset({"fillStyle", "strokeStyle"})

SVG_COLOURS = frozenset(
    """aliceblue antiquewhite aqua aquamarine azure beige bisque black blanchedalmond blue blueviolet
    brown burlywood cadetblue chartreuse chocolate coral cornflowerblue cornsilk crimson cyan darkblue
    darkcyan darkgoldenrod darkgray darkgreen darkgrey darkkhaki darkmagenta darkolivegreen darkorange
    darkorchid darkred darksalmon darkseagreen darkslateblue darkslategray darkslategrey darkturquoise
    darkviolet deeppink deepskyblue dimgray dimgrey dodgerblue firebrick floralwhite forestgreen fuchsia
    gainsboro ghostwhite gold goldenrod gray grey green greenyellow honeydew hotpink indianred indigo
    ivory khaki lavender lavenderblush lawngreen lemonchiffon lightblue lightcoral lightcyan
    lightgoldenrodyellow lightgray lightgreen lightgrey lightpink lightsalmon lightseagreen lightskyblue
    lightslategray lightslategrey lightsteelblue lightyellow lime limegreen linen magenta maroon
    mediumaquamarine mediumblue mediumorchid mediumpurple mediumseagreen mediumslateblue
    mediumspringgreen mediumturquoise mediumvioletred midnightblue mintcream mistyrose moccasin
    navajowhite navy oldlace olive olivedrab orange orangered orchid palegoldenrod palegreen
    paleturquoise palevioletred papayawhip peachpuff peru pink plum powderblue purple rebeccapurple red
    rosybrown royalblue saddlebrown salmon sandybrown seagreen seashell sienna silver skyblue slateblue
    slategray slategrey snow springgreen steelblue tan teal thistle tomato turquoise violet wheat white
    whitesmoke yellow yellowgreen""".split()
)

_HEX_COLOUR = re.compile(r"#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})")
_HEX_LONG = re.compile(r"#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6})")
_HEX_PREFIX = re.compile(
    r"#[0-9a-fA-F]{0,7}"
)  # the start of a colour built by concatenation
_RICH_COLOUR = re.compile(  # `color="#cc0000"`, `color:red`, `background-color: navy` inside a string
    r"(?:color|background(?:-color)?)\s*[:=]\s*\\?[\"']?\s*(?:#[0-9a-f]{3,8}|"
    + "|".join(sorted(SVG_COLOURS, key=len, reverse=True))
    + r")\b",
    re.IGNORECASE,
)
_COLOUR_CALL = re.compile(r"\bQt\s*\.\s*(?:rgba|hsla|hsva|color)\s*\(")
_COLOUR_FUNCTION = re.compile(r"\bQt\s*\.\s*(?:lighter|darker|tint|alpha)\s*\(")
_BINDING = re.compile(
    r"(?:^|(?<=[{;,]))[ \t]*(?:(?:required|readonly|default)[ \t]+)*"
    r"(?:property[ \t]+([\w.<>]+)[ \t]+)?([A-Za-z_][\w.]*)[ \t]*:(?!:)",
    re.MULTILINE,
)
_ASSIGN = re.compile(r"(?<![\w$])([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)[ \t]*=(?![=>])")
_COLOUR_NAME = re.compile(r"(?:^|\.)\w*[Cc]olor$")
_TR_CALL = re.compile(
    r"\b(?:qsTr|qsTranslate|QT_TR_NOOP|QT_TRANSLATE_NOOP|qsTrId)\s*\("
)
_TR_START = re.compile(r"\b(qsTr|QT_TR_NOOP|qsTranslate|QT_TRANSLATE_NOOP)\s*\(\s*")
_NOT_TEXT_CALLS = (
    re.compile(r"\bconsole\s*\.\s*\w+\s*\("),
    re.compile(
        r"\bQt\s*\.\s*(?:format(?:Date|Time|DateTime)|createComponent|resolvedUrl"
        r"|openUrlExternally|binding)\s*\("
    ),
    re.compile(
        r"\.\s*(?:toLocale(?:Date|Time)?String|indexOf|lastIndexOf|startsWith|endsWith|includes"
        r"|replace|split|join|hasOwnProperty|setProperty|get)\s*\("
    ),
)
_BLANKS = re.compile(r"\s*")
_DIRECTIVE = re.compile(r"[ \t]*(?:import|pragma)\b")
_LINT_OK = re.compile(r"//[ \t]*lint-ok:[ \t]*(.*)")
MIN_REASON = 8  # characters in the reason of a `// lint-ok:` waiver
_CASE = re.compile(r"\bcase\s*$")
_ESCAPE = re.compile(r"\\(u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|.)", re.DOTALL)
_SIMPLE_ESCAPES = {
    "n": "\n",
    "t": "\t",
    "r": "\r",
    "b": "\b",
    "f": "\f",
    "v": "\v",
    "\n": "",
}
_COMPARISONS = ("===", "!==", "==", "!=")
_CONTINUES_AFTER = (
    "?:+-*/%&|<>="  # a value that ends with one of these goes on in the next line
)
_CONTINUES_BEFORE = (
    "?:+-*/%&|<>=."  # a line that starts with one of these goes on from the last
)


class ToolMissing(Exception):
    """`pyside6-lrelease` was not found, so the compiled files cannot be checked."""


class _Literal(NamedTuple):
    start: int  # offset of the opening quote
    end: int  # offset just after the closing quote
    line: int  # 1-based line of the opening quote
    raw: str  # text between the quotes, as written


class _Source(NamedTuple):
    text: str  # the source without comments
    masked: str  # `text` with the inside of every string replaced by `_`
    literals: list[_Literal]
    ok_lines: frozenset[int]  # lines ending with `// lint-ok: <reason>`


def _scan(source: str) -> _Source:
    """Find comments and string literals. Every output keeps the offsets and line breaks of `source`."""
    stripped: list[str] = []
    masked: list[str] = []
    raw_literals: list[tuple[int, int, str]] = []
    ok_lines: set[int] = set()
    n = len(source)
    i = 0
    while i < n:
        c = source[i]
        two = source[i : i + 2]
        if two == "//":
            j = source.find("\n", i)
            j = n if j < 0 else j
            waiver = _LINT_OK.match(source, i)
            if waiver and len(waiver.group(1).strip()) >= MIN_REASON:
                ok_lines.add(source.count("\n", 0, i) + 1)
            stripped.append(" " * (j - i))
            masked.append(" " * (j - i))
            i = j
        elif two == "/*":
            j = source.find("*/", i + 2)
            j = n if j < 0 else j + 2
            blank = "".join("\n" if ch == "\n" else " " for ch in source[i:j])
            stripped.append(blank)
            masked.append(blank)
            i = j
        elif c in "\"'`":
            j = i + 1
            while j < n and source[j] != c:
                if source[j] == "\\":
                    j += 1
                elif source[j] == "\n" and c != "`":
                    break  # an unterminated string ends at its line
                j += 1
            end = min(j + 1, n) if j < n and source[j] == c else min(j, n)
            body_end = end - 1 if end > i + 1 and source[end - 1] == c else end
            raw_literals.append((i, end, source[i + 1 : body_end]))
            stripped.append(source[i:end])
            inner = "".join(
                "\n" if ch == "\n" else "_" for ch in source[i + 1 : body_end]
            )
            masked.append(c + inner + source[body_end:end])
            i = end
        else:
            stripped.append(c)
            masked.append(c)
            i += 1
    text = "".join(stripped)
    starts = [0] + [m.end() for m in re.finditer("\n", text)]
    literals = [
        _Literal(s, e, bisect.bisect_right(starts, s), raw)
        for s, e, raw in raw_literals
    ]
    return _Source(text, "".join(masked), literals, frozenset(ok_lines))


def _line_of(source: str, offset: int) -> int:
    return source.count("\n", 0, offset) + 1


def _value_end(masked: str, start: int) -> int:
    """Where the value that starts at `start` ends: at a `;`, a `,` or an unmatched closing bracket,
    or at a line break unless the value goes on (an operator ends the line or starts the next)."""
    depth = 0
    last = ""  # the last character of the value that is not a blank
    n = len(masked)
    i = start
    while i < n:
        c = masked[i]
        if c in "([{":
            depth += 1
        elif c in ")]}":
            if depth == 0:
                return i
            depth -= 1
        elif depth == 0 and c in ";,":
            return i
        elif depth == 0 and c == "\n":
            at = _BLANKS.match(masked, i).end()
            following = masked[at : at + 1]
            goes_on = last in _CONTINUES_AFTER or (
                bool(following) and following in _CONTINUES_BEFORE
            )
            if last and not goes_on:
                return i
        if not c.isspace():
            last = c
        i += 1
    return n


def _call_spans(masked: str, pattern: re.Pattern[str]) -> list[tuple[int, int]]:
    """(open, close) offsets of the parentheses of each call matching `pattern`, which ends at `(`."""
    spans = []
    for m in pattern.finditer(masked):
        depth = 0
        for j in range(m.end() - 1, len(masked)):
            if masked[j] == "(":
                depth += 1
            elif masked[j] == ")":
                depth -= 1
                if depth == 0:
                    spans.append((m.end() - 1, j))
                    break
        else:
            spans.append((m.end() - 1, len(masked)))
    return spans


def _within(offset: int, spans: list[tuple[int, int]]) -> bool:
    return any(a <= offset < b for a, b in spans)


def _unescape(raw: str) -> str:
    def one(m: re.Match[str]) -> str:
        code = m.group(1)
        if code[0] in "ux" and len(code) > 1:
            return chr(int(code[1:], 16))
        return _SIMPLE_ESCAPES.get(code, code)

    return _ESCAPE.sub(one, raw)


def strip_comments(source: str) -> str:
    """`source` without `//` and `/* */` comments. Line numbers and the inside of strings stay.

    Blind spot: a regular-expression literal holding `//` or `/*` reads as a comment."""
    return _scan(source).text


def _is_colour_name(name: str, declared: str | None = None) -> bool:
    return (
        declared == "color"
        or bool(_COLOUR_NAME.search(name))
        or name.rsplit(".", 1)[-1] in COLOUR_PROPERTIES
        or name.startswith(COLOUR_PREFIXES)
    )


def _colour_spans(masked: str) -> list[tuple[int, int]]:
    """Stretches of text where a hex string is read as a colour: the value of a colour property, the
    value side of an assignment to one, and the arguments of `Qt.lighter` and its kin."""
    spans = []
    for m in _BINDING.finditer(masked):
        if _is_colour_name(m.group(2), m.group(1)):
            spans.append((m.end(), _value_end(masked, m.end())))
    for m in _ASSIGN.finditer(masked):
        if _is_colour_name(m.group(1)):
            spans.append((m.end(), _value_end(masked, m.end())))
    return spans + _call_spans(masked, _COLOUR_FUNCTION)


def _colour_literals(s: _Source) -> set[int]:
    """Offsets of the literals that name a colour."""
    masked = s.masked
    translated = _call_spans(masked, _TR_CALL)
    spans = _colour_spans(masked)
    plus = re.compile(r"\s*\+")
    found = set()
    for lit in s.literals:
        if _HEX_LONG.search(lit.raw) or _RICH_COLOUR.search(lit.raw):
            found.add(
                lit.start
            )  # anywhere, even in a translated text: rich text has no colours
        elif _within(lit.start, translated):
            continue
        elif lit.raw.strip().lower() in SVG_COLOURS:
            found.add(lit.start)  # a colour name is a colour wherever it stands
        elif _within(lit.start, spans) and (
            _HEX_COLOUR.fullmatch(lit.raw)
            or (_HEX_PREFIX.fullmatch(lit.raw) and plus.match(masked, lit.end))
        ):
            found.add(lit.start)
    return found


def colour_violations(source: str) -> list[tuple[int, str]]:
    """(line, text) for each colour named in the source. The caller leaves the theme out.
    `// lint-ok:` never waives a colour.

    Caught:
    - a string with `#` and 6 or 8 hex digits in it, or with `color=`, `color:` or `background` followed
      by a colour value (rich text), even inside `qsTr`;
    - a string that is exactly an SVG colour name (case-insensitive), whatever the property, outside a
      translation call;
    - in a colour context (a property called `color` or ending in `Color`, a `property color`,
      `palette.*`, `Material.*`, `Universal.*`, `fillStyle`, `strokeStyle`, the value side of an
      assignment to one, a literal argument of `Qt.lighter/darker/tint/alpha`): a whole-string hex
      colour of 3, 4, 6 or 8 digits, and a string starting with `#` and followed by `+`;
    - `Qt.rgba(`, `Qt.hsla(`, `Qt.hsva(`, `Qt.color(`.
    The text is the literal without its quotes, or the call. "transparent" is allowed.

    Blind spots: a colour held in a variable or a model, or built from parts; CSS functions such as
    "rgb(1,2,3)" (Qt does not read them); a 3 or 4 digit hex string outside a colour context (reported
    by `untranslated` as text if it has a letter)."""
    s = _scan(source)
    hits = _colour_literals(s)
    found = {(lit.line, lit.raw) for lit in s.literals if lit.start in hits}
    for m in _COLOUR_CALL.finditer(s.masked):
        found.add((_line_of(s.masked, m.start()), re.sub(r"\s+", "", m.group(0))))
    return sorted(found)


def _has_letter(raw: str) -> bool:
    return any(ch.isalpha() for ch in _ESCAPE.sub("", raw))


def untranslated(source: str) -> list[tuple[int, str]]:
    """(line, literal) for each string literal with a letter in it that is not inside `qsTr(...)`,
    `qsTranslate(...)`, `QT_TR_NOOP(...)`, `QT_TRANSLATE_NOOP(...)` or `qsTrId(...)`, wherever it is:
    a binding, a handler, a function body, a call argument, an array, over several lines.

    Left out:
    - `import` and `pragma` lines;
    - the value (to its end, over several lines) of a binding or an assignment (`x.state = "run"`)
      of a `FREE_FORM` property; and of an `ENUM_LIKE` one when the string looks like an identifier
      (`ENUM_VALUE`). `ALWAYS_TRANSLATED` names are never left out;
    - a literal compared with `==`, `!=`, `===` or `!==`, a `case` label, an index `x["k"]`;
    - arguments of `console.*`, `Qt.formatDate/formatTime/formatDateTime`, `Qt.createComponent`,
      `Qt.resolvedUrl`, `Qt.openUrlExternally`, `Qt.binding`, and the methods `toLocale*String`,
      `indexOf`, `lastIndexOf`, `startsWith`, `endsWith`, `includes`, `replace`, `split`, `join`,
      `hasOwnProperty`, `setProperty`, `get`;
    - a literal that `colour_violations` reports, and "transparent" in a colour context;
    - the literals of a line that ends with `// lint-ok: <reason>` (a reason of at least 8
      characters; it waives the whole line, nothing else).
    A unit symbol or a code word that is not text therefore needs `// lint-ok:` or `qsTr`. A custom
    state-like property (`property string mode: "edit"`) is reported: use an enum.

    Blind spots: a string with no letter ("%1", "›"); a string built from parts that have no letter
    each; a message that `.arg(...)` fills with a word (the word is reported, on purpose); an
    identifier-like string in an `ENUM_LIKE` property that people do read (`name: "alice"`)."""
    s = _scan(source)
    masked = s.masked
    exempt = _call_spans(masked, _TR_CALL)
    for pattern in _NOT_TEXT_CALLS:
        exempt += _call_spans(masked, pattern)
    free: list[tuple[int, int]] = []
    enum: list[tuple[int, int]] = []
    named = [(m.group(2), m.end()) for m in _BINDING.finditer(masked)]
    named += [(m.group(1), m.end()) for m in _ASSIGN.finditer(masked)]
    for name, end in named:
        last = name.rsplit(".", 1)[-1]
        if name in ALWAYS_TRANSLATED:
            continue
        if last in FREE_FORM:
            free.append((end, _value_end(masked, end)))
        elif last in ENUM_LIKE:
            enum.append((end, _value_end(masked, end)))
    colours = _colour_literals(s)
    colour_spans = _colour_spans(masked)
    found: set[tuple[int, str]] = set()
    for lit in s.literals:
        if not _has_letter(lit.raw) or lit.line in s.ok_lines or lit.start in colours:
            continue
        if lit.raw == "transparent" and _within(lit.start, colour_spans):
            continue  # the one colour word that is allowed
        if _within(lit.start, exempt) or _within(lit.start, free):
            continue
        if _within(lit.start, enum) and ENUM_VALUE.fullmatch(lit.raw):
            continue
        line_start = masked.rfind("\n", 0, lit.start) + 1
        if _DIRECTIVE.match(masked, line_start):
            continue
        before = masked[: lit.start].rstrip()
        after = masked[lit.end :].lstrip()
        if before.endswith(_COMPARISONS) or after.startswith(_COMPARISONS):
            continue
        if _CASE.search(before) or (before.endswith("[") and after.startswith("]")):
            continue
        found.add((lit.line, lit.raw))
    return sorted(found)


def _tr_calls(source: str) -> list[tuple[str | None, str]]:
    """(context or None, source text) of each translation call. `qsTr` and `QT_TR_NOOP` have no
    context of their own (None: the file's); `qsTranslate("ctx", "text")` and
    `QT_TRANSLATE_NOOP("ctx", "text")` name it."""
    s = _scan(source)
    by_start = {lit.start: lit for lit in s.literals}
    calls: list[tuple[str | None, str]] = []
    comma = re.compile(r"\s*,\s*")
    for m in _TR_START.finditer(s.masked):
        first = by_start.get(m.end())
        if first is None:
            continue
        if m.group(1) in ("qsTr", "QT_TR_NOOP"):
            calls.append((None, _unescape(first.raw)))
            continue
        sep = comma.match(s.masked, first.end)
        second = by_start.get(sep.end()) if sep else None
        if second is not None:
            calls.append((_unescape(first.raw), _unescape(second.raw)))
    return calls


def tr_strings(source: str) -> set[str]:
    """The source strings of the translation calls (`qsTr`, `QT_TR_NOOP`, and the second argument of
    `qsTranslate` and `QT_TRANSLATE_NOOP`), with escapes resolved.

    Not supported: a string built with `+` inside the call, or given by a variable; `untranslated`
    reports the parts that sit outside a call, so do not write it."""
    return {text for _, text in _tr_calls(source)}


def tr_messages(source: str, context: str) -> set[tuple[str, str]]:
    """(context, source text) of each translation call, where `context` is that of the file's
    own `qsTr` calls (QML uses the file name without its extension)."""
    return {(ctx or context, text) for ctx, text in _tr_calls(source)}


class _Entry(NamedTuple):
    text: str
    finished: bool
    numerus: bool
    forms: tuple[str, ...]


def _worse(a: _Entry, b: _Entry) -> _Entry:
    """The entry that counts when one message is found twice: unfinished or with fewer forms."""
    return _Entry(
        a.text or b.text,
        a.finished and b.finished,
        a.numerus and b.numerus,
        a.forms if len(a.forms) <= len(b.forms) else b.forms,
    )


def _ts_entries(ts_path: Path) -> dict[tuple[str, str], _Entry]:
    entries: dict[tuple[str, str], _Entry] = {}
    for context in ET.parse(ts_path).getroot().iter("context"):
        name = context.findtext("name") or ""
        for message in context.iter("message"):
            source = message.findtext("source") or ""
            translation = message.find("translation")
            kind = translation.get("type") if translation is not None else None
            if kind in ("vanished", "obsolete"):
                continue
            numerus = message.get("numerus") == "yes"
            forms: tuple[str, ...] = ()
            text = ""
            if translation is not None:
                forms = tuple(f.text or "" for f in translation.findall("numerusform"))
                text = forms[0] if numerus and forms else (translation.text or "")
            entry = _Entry(text, kind != "unfinished", numerus, forms)
            key = (name, source)
            entries[key] = _worse(entries[key], entry) if key in entries else entry
    return entries


def ts_messages(ts_path: Path) -> dict[str, tuple[str, bool]]:
    """source -> (translation, finished?) of a Qt Linguist file. For a plural message the translation
    is its first form. Messages marked `vanished` or `obsolete` are left out. A source in several
    contexts counts once, and as unfinished if any of them is."""
    merged: dict[str, _Entry] = {}
    for (_, source), entry in _ts_entries(ts_path).items():
        merged[source] = _worse(merged[source], entry) if source in merged else entry
    return {s: (e.text, e.finished) for s, e in merged.items()}


def _qml_messages(qml_dir: Path) -> set[tuple[str, str]]:
    found: set[tuple[str, str]] = set()
    if qml_dir.is_dir():
        for path in sorted(qml_dir.rglob("*.qml")):
            found |= tr_messages(path.read_text(encoding="utf-8"), path.stem)
    return found


def _plural_problem(entry: _Entry) -> bool:
    return (
        not entry.numerus
        or len(entry.forms) < 2
        or any(not form.strip() for form in entry.forms)
    )


def translation_problems(qml_dir: Path, i18n_dir: Path) -> list[str]:
    """Plain sentences about what is missing or out of date in the translations; [] when all is well.

    Messages are keyed by (context, source): the context of a `qsTr` in a QML file is the file name
    without its extension; `qsTranslate("ctx", ...)` names its own. Checked: each such pair is in
    `app_en.ts` and `app_it.ts`; no used Italian message is unfinished or empty; a plural (`%n` or
    `numerus`) message has at least two forms, none of them blank, in Italian, and in English when the
    source has `%n`; no message is left that no QML uses (so strings that only Python code translates
    would be reported: keep them out of these files); each `.ts` has its `.qm`; a `.ts` that is not
    valid XML is a problem. Nothing is reported when the QML has no `qsTr` and `i18n_dir` is missing."""
    used = _qml_messages(qml_dir)
    if not i18n_dir.is_dir():
        if not used:
            return []
        return [
            f"The translations folder {i18n_dir.name} is missing, but the QML has {len(used)} texts"
        ]
    problems = []
    for lang in ("en", "it"):
        ts_path = i18n_dir / f"app_{lang}.ts"
        if not ts_path.is_file():
            problems.append(f"{ts_path.name} is missing")
            continue
        try:
            entries = _ts_entries(ts_path)
        except ET.ParseError as error:
            problems.append(f"{ts_path.name} is not valid XML: {error}")
            continue
        for ctx, source in sorted(used - entries.keys()):
            problems.append(f"{ts_path.name} lacks the text {source!r} of {ctx}")
        for ctx, source in sorted(entries.keys() - used):
            problems.append(
                f"{ts_path.name} holds {source!r} of {ctx}, which no QML file uses any more"
            )
        for (ctx, source), entry in sorted(entries.items()):
            if (ctx, source) not in used:
                continue
            plural = entry.numerus or "%n" in source
            if lang == "it":
                if not entry.finished:
                    problems.append(
                        f"{ts_path.name}: {source!r} of {ctx} is not translated (unfinished)"
                    )
                elif plural and _plural_problem(entry):
                    problems.append(
                        f"{ts_path.name}: the plural text {source!r} of {ctx} lacks forms"
                    )
                elif not plural and not entry.text.strip():
                    problems.append(
                        f"{ts_path.name}: {source!r} of {ctx} is not translated (empty)"
                    )
            elif "%n" in source and _plural_problem(entry):
                problems.append(
                    f"{ts_path.name}: the plural text {source!r} of {ctx} lacks forms"
                )
    for ts_path in sorted(i18n_dir.glob("app_*.ts")):
        if not ts_path.with_suffix(".qm").is_file():
            problems.append(
                f"{ts_path.with_suffix('.qm').name} is missing: compile {ts_path.name}"
            )
    return problems


def _find_lrelease() -> str:
    for name in ("pyside6-lrelease", "pyside6-lrelease.exe"):
        beside = Path(sys.executable).parent / name
        if beside.is_file():
            return str(beside)
    found = shutil.which("pyside6-lrelease")
    if found is None:
        raise ToolMissing(
            "pyside6-lrelease was not found next to the Python or on PATH"
        )
    return found


def stale_qm(i18n_dir: Path) -> list[str]:
    """Sentences for each `app_*.ts` whose `.qm` is missing or differs from what `pyside6-lrelease`
    makes of it. Raises `ToolMissing` when the tool cannot be found. [] when `i18n_dir` is missing.

    The committed `.qm` must come from `pyside6-lrelease` with no option, as the check does."""
    if not i18n_dir.is_dir():
        return []
    sources = sorted(i18n_dir.glob("app_*.ts"))
    if not sources:
        return []
    tool = _find_lrelease()
    problems = []
    with tempfile.TemporaryDirectory() as tmp:
        for ts_path in sources:
            committed = ts_path.with_suffix(".qm")
            if not committed.is_file():
                problems.append(f"{committed.name} is missing: compile {ts_path.name}")
                continue
            made = Path(tmp) / committed.name
            run = subprocess.run(
                [tool, str(ts_path), "-qm", str(made)],
                capture_output=True,
                text=True,
                timeout=120,
            )
            if run.returncode != 0 or not made.is_file():
                detail = (run.stderr or run.stdout).strip().splitlines()[-1:] or [
                    "no message"
                ]
                problems.append(f"{ts_path.name} does not compile: {detail[0]}")
            elif made.read_bytes() != committed.read_bytes():
                problems.append(
                    f"{committed.name} is out of date: compile {ts_path.name} again"
                )
    return problems
