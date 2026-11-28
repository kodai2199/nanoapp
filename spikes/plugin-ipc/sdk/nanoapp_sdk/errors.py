"""Exceptions shared by the author API and the worker runtime."""

import builtins
import traceback


class LimitError(Exception):
    """A request went beyond the safety limits from bench.toml."""


class Aborted(BaseException):
    """The run was aborted at a checkpoint.

    Derives from BaseException so an author's `except Exception` cannot swallow it.
    """


class RemoteError(Exception):
    """An error raised on the other side of the protocol whose type is not known here."""


_KNOWN: dict[str, type[BaseException]] = {"LimitError": LimitError, "Aborted": Aborted}


def error_payload(exc: BaseException) -> dict:
    """The protocol form of an exception: `{"type", "message", "traceback"}`."""
    return {
        "type": type(exc).__name__,
        "message": str(exc),
        "traceback": "".join(traceback.format_exception(exc)),
    }


def rebuild_exception(error: dict) -> BaseException:
    """Recreate an exception from `error_payload` with the same type name where possible."""
    name = str(error.get("type", "RemoteError"))
    message = str(error.get("message", ""))
    cls = _KNOWN.get(name)
    if cls is None:
        candidate = getattr(builtins, name, None)
        if isinstance(candidate, type) and issubclass(candidate, Exception):
            cls = candidate
    if cls is None:
        cls = type(name, (RemoteError,), {"__module__": __name__})
    try:
        exc = cls(message)
    except Exception:
        exc = RemoteError(f"{name}: {message}")
    remote = error.get("traceback")
    if remote:
        exc.add_note(f"Remote traceback:\n{remote}")
    return exc
