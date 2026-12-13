"""Checks on the QML files, read as text (M4 spec, "How the look is kept honest").

Standard library only: no Qt import, no window. Two checks:

- no colour outside the theme (`colour_violations`);
- no untranslated text (`untranslated`).

That the `.ts` and `.qm` files match the QML is `scripts/translations.py --check`, run by
`tests/rules/test_translations.py`.

The reading is lexical, not a parse of QML. A small scanner finds the comments and the string literals
(three kinds of quotes); the checks then work on the text with comments blanked and string contents
masked, so a bracket or a `//` inside a string never confuses them. Both text checks fail closed: a
string with a letter in it is reported unless something says it is not for people to read. What each
check still does not see is listed in its docstring.
"""

import bisect
import re
from pathlib import Path
from typing import NamedTuple

REPO = Path(__file__).resolve().parent.parent
QML_DIR = REPO / "src" / "nanoapp" / "qml"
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
        "outcome",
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
_NOT_TEXT_CALLS = (
    re.compile(r"\bconsole\s*\.\s*\w+\s*\("),
    re.compile(
        r"\bQt\s*\.\s*(?:format(?:Date|Time|DateTime)|createComponent|resolvedUrl"
        r"|openUrlExternally|binding)\s*\("
    ),
    re.compile(
        r"\b[A-Z]\w*\s*\.\s*act\s*\("
    ),  # a bridge's action: its name and args are commands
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
      `Qt.resolvedUrl`, `Qt.openUrlExternally`, `Qt.binding`, `X.act(...)` (a bridge's action), and the methods `toLocale*String`,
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
