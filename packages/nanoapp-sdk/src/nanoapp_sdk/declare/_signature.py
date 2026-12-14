"""What ``@experiment``, ``@analysis`` and ``@driver`` share: where a declaration is, how it
refuses, and how the arguments of a declared function are read."""

from __future__ import annotations

import inspect
import linecache
import os

from nanoapp_sdk._text import check_text
from nanoapp_sdk.errors import DeclarationError


def refuser(where: str):
    """The ``refuse(message)`` of a declaration: raises ``DeclarationError`` after ``where``."""

    def refuse(message):
        raise DeclarationError(f"{where} {message}")

    return refuse


def checked_name(refuse, name, what: str, example: str) -> str:
    """The declaration's ``name`` as text, or ``refuse(message)``."""
    try:
        return check_text(name, what, example, blank_ok=False)
    except DeclarationError as error:
        refuse(str(error))


def where_of(func) -> str:
    """``file.py:line`` of the ``def`` line (the decorators come before it)."""
    code = func.__code__
    line = code.co_firstlineno
    lines = linecache.getlines(code.co_filename)
    for number in range(line, len(lines) + 1):
        if lines[number - 1].lstrip().startswith(("def ", "async def ")):
            line = number
            break
    return f"{os.path.basename(code.co_filename)}:{line}:"


def takes_form(func) -> bool:
    """True when ``func`` can be called with the form as its one positional argument."""
    if not callable(func):
        return False
    try:
        inspect.signature(func).bind(None)
    except TypeError:
        return False
    except ValueError:  # a signature that cannot be read: take it on trust
        pass
    return True


def arguments_after_run(func, refuse, other: str):
    """The arguments of ``func`` after ``run``, each checked as it is handed out.

    ``refuse(message)`` when the signature cannot be read, does not start with ``run``, or an
    argument is ``*args``, ``**kwargs``, keyword-only, positional-only or called ``field``.
    ``other`` says what else an argument may be besides a parameter, for the last message.
    """
    try:
        arguments = list(inspect.signature(func, eval_str=True).parameters.values())
    except (
        Exception
    ) as error:  # NameError, SyntaxError...: an annotation is not readable
        refuse(_unreadable(func, error))
    if not arguments or arguments[0].name != "run":
        refuse("the first argument must be called 'run': write def f(run, ...)")
    for arg in arguments[1:]:
        if arg.kind in (arg.VAR_POSITIONAL, arg.VAR_KEYWORD):
            refuse(
                f"'{arg.name}': *args and **kwargs are not allowed; name each argument"
            )
        if arg.kind is not arg.POSITIONAL_OR_KEYWORD:
            refuse(f"'{arg.name}': write it as an ordinary argument")
        if arg.name == "field":
            refuse(
                "'field': this name is taken by Form.field(name); "
                f"call the {other} something else"
            )
        yield arg


def _annotation_texts(func) -> dict:
    """The annotations of ``func`` as written; from 3.14 reading them may itself raise NameError."""
    try:
        import annotationlib  # Python 3.14 and newer
    except ImportError:
        return getattr(func, "__annotations__", {})
    return annotationlib.get_annotations(func, format=annotationlib.Format.STRING)


def _unreadable(func, error) -> str:
    """The message for an annotation of ``func`` that ``eval_str`` could not evaluate."""
    hint = (
        "import every name an annotation uses at module level, not under "
        "TYPE_CHECKING or inside a function"
    )
    namespace = dict(getattr(func, "__globals__", {}))
    for argument, text in _annotation_texts(func).items():
        if isinstance(text, str):
            try:
                eval(text, namespace)
            except Exception as problem:
                return (
                    f"'{argument}': the annotation {text!r} cannot be read "
                    f"({problem}); {hint}"
                )
    return f"the annotations cannot be read ({error}); {hint}"


def declared_kind(obj) -> str | None:
    """``"experiment"``, ``"analysis"`` or ``"driver"`` as ``obj.__nanoapp__`` says, else None."""
    return getattr(
        getattr(getattr(obj, "__nanoapp__", None), "spec", None), "kind", None
    )
