"""Text an author writes for people: one text, or one text per language."""

from __future__ import annotations

from nanoapp_sdk.errors import DeclarationError

DEFAULT_LANGUAGE = "en"


def check_text(value, what: str, example: str, *, blank_ok: bool = True):
    """Return ``value`` (a text, or a ``{"en": ..., "it": ...}`` mapping), or refuse.

    A text is the same in every language. A mapping holds one text per language code
    and must have ``"en"``. ``what`` names the field in the message, ``example`` shows
    a correct text, for example ``'"Drain voltage"'``. A copy of a mapping is returned.

    Example:

        >>> from nanoapp_sdk._text import check_text
        >>> check_text({"en": "Drain", "it": "Drain"}, "label", '"Drain"')
        {'en': 'Drain', 'it': 'Drain'}
        >>> check_text("Drain", "label", '"Drain"')
        'Drain'
    """
    if isinstance(value, str):
        if not blank_ok and not value.strip():
            raise DeclarationError(
                f"{what} is empty: write text, for example {example}"
            )
        return value
    if not isinstance(value, dict):
        raise DeclarationError(
            f"{what} must be text, for example {example}, or one text per language, "
            f'for example {{"en": {example}, "it": ...}}; got {value!r}'
        )
    for code, text in value.items():
        if not isinstance(code, str) or not code.strip():
            raise DeclarationError(
                f'{what}: a language is written as a code such as "en"; got {code!r}'
            )
        if not isinstance(text, str) or (not blank_ok and not text.strip()):
            raise DeclarationError(
                f"{what}: the text in language '{code}' must be "
                f"{'' if blank_ok else 'non-empty '}text; got {text!r}"
            )
    if DEFAULT_LANGUAGE not in value:
        raise DeclarationError(
            f'{what}: the "{DEFAULT_LANGUAGE}" text is required (the one shown when '
            f"a language is missing), for example "
            f'{{"{DEFAULT_LANGUAGE}": {example}}}; got languages {", ".join(value) or "none"}'
        )
    return dict(value)


def plain(value) -> str:
    """The text as one string: the text itself, or the English one of a mapping."""
    if isinstance(value, dict):
        return str(value.get(DEFAULT_LANGUAGE, ""))
    return str(value)


def readable(name: str) -> str:
    """An argument or column name made readable: ``vg_start`` is ``Vg start``.

    Runs of underscores become one space and the first letter becomes a capital. A name that
    already has a capital letter (``dVth``, ``gateV``) is kept as written, apart from the
    underscores.

    Example:

        >>> from nanoapp_sdk._text import readable
        >>> readable("drain_v")
        'Drain v'
        >>> readable("dVth")
        'dVth'
    """
    text = " ".join(part for part in name.split("_") if part)
    if any(char.isupper() for char in text):
        return text
    return text[:1].upper() + text[1:]
