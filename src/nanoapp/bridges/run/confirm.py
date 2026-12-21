"""The Before-run sheet: what an experiment's `confirm` says of the form about to start."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from nanoapp_core.runcontrol import Request

from nanoapp_core.errors import Refused
from nanoapp_core.problems import LANGUAGES, Problem, words
from nanoapp_core.plotmodel import say
from nanoapp.bridges.base import said
from nanoapp.bridges.run.parts import drop_callbacks


class RunConfirm:
    """Owns the sheet: the request it was asked about, the lines the control gave and whether
    they came. It publishes `confirming`, `confirmation` and `confirmReady` through `publish`
    and knows the form only as `request()` (the form's request now: the sheet is stale when it
    differs from the one asked) and the bridge only through the callables it is given."""

    def __init__(
        self,
        *,
        launch: Callable[..., None],
        drop_launches: Callable[..., None],
        publish: Callable[..., None],
        request: Callable[[], Request | None],
        language: Callable[[], str],
        refused: Callable[[str, dict[str, Any]], None],
        labels: Callable[[], Mapping[str, Any]],
    ) -> None:
        self._launch = launch
        self._drop_launches = drop_launches
        self._publish = publish
        self._request = request
        self._language = language
        self._refused = refused
        self._labels = labels
        self._asked: Request | None = None
        self._lines: tuple = ()
        self._ready = False

    def release(self) -> None:
        self._asked, self._lines, self._ready = None, (), False
        drop_callbacks(self)

    @property
    def ready(self) -> bool:
        return self._ready

    def ask(self, control: Any, request: Request, adds: bool = False) -> None:
        """Ask the control for the sheet of `request` (`adds`: to queue it); the answer comes through `_answered`."""
        self._asked, self._lines, self._ready = request, (), False
        self._publish(
            confirming=True, confirmation=[], confirmReady=False, confirmAdds=adds
        )
        self._launch(
            "confirm",
            lambda: control.confirm(request),
            lambda result: self._answered(result, None),
            lambda error: self._answered(None, error),
        )

    def drop(self) -> None:
        """No sheet: an answer still to come is stale."""
        self._drop_launches("confirm")
        self._asked, self._lines, self._ready = None, (), False
        self._publish(confirming=False, confirmation=[], confirmReady=False)

    def relabel(self) -> None:
        """The app's language changed: the lines again."""
        self._publish(confirmation=self._text())

    def accept(self) -> tuple:
        """The lines the person confirmed, the sheet closed; `stale` (and the sheet gone) when
        the form went on since it was asked."""
        lines = self._lines
        if self._request() != self._asked:
            self.drop()
            raise Refused(Problem("stale"))
        self.drop()
        return lines

    def _text(self) -> list[str]:
        language = self._language()
        return [say(line, language) for line in self._lines]

    def _answered(self, result: Any, error: BaseException | None) -> None:
        if self._asked is None or self._request() != self._asked:
            self.drop()  # the form went on while it waited
            self._refused("start", said(Problem("stale")))
            return
        shown: dict[str, Any] = {}
        if error is None and getattr(result, "error", None):
            failure = result.error
            kind, text = failure.get("type") or "", failure.get("message") or ""
            problem = Problem("confirm-error", {"text": str(text or kind)})
        elif error is None and getattr(result, "problems", None):
            fields, shown = self._problems(result.problems)
            problem = Problem("confirm-problem", {"lines": fields})
        elif error is not None:
            problem = Problem("confirm-failed", {"detail": str(error)})
        else:
            self._lines, self._ready = tuple(result.lines), True
            self._publish(confirmation=self._text(), confirmReady=True)
            return
        self.drop()
        self._refused("start", said(problem, **shown))

    def _problems(
        self, problems: Sequence[Mapping[str, Any]]
    ) -> tuple[list[str], dict[str, Any]]:
        """The summary's problems, one line per field, `label: message, message`: the fields (the
        facts) and the lines in each language (`shown`: the author's own words for the sentence)."""
        found: dict[str, list[Any]] = {}
        names_itself: set[str] = (
            set()
        )  # "Choose a file for “X”" already names its field
        for item in problems:
            field = str(item.get("field") or "")
            message = item.get("message")
            if item.get("code") == "missing-file":
                names_itself.add(field)
                message = words(Problem("missing-file", item.get("facts") or {}))
            found.setdefault(field, []).append(message)
        labels = self._labels()

        def line(name: str, messages: list[Any], language: str) -> str:
            said = ", ".join(say(message, language) for message in messages)
            return (
                f"{say(labels.get(name), language) or name}: {said}"
                if name and name not in names_itself
                else said
            )

        return list(found), {
            "lines": [
                {language: line(name, messages, language) for language in LANGUAGES}
                for name, messages in found.items()
            ]
        }
