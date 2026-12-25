"""The run opened in the Runs bridge: its details, plots, parameters card and analyses card."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject

from nanoapp_core.datafolder import name_parts_of
from nanoapp_core.plugins import ParamSpec
from nanoapp_core.plotmodel import say
from nanoapp.bridges._text import analysis_name, heading_name
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.runs.common import _nothing
from nanoapp.bridges.runs.reading import _exports_of, _worded_choice
from nanoapp.plot import BuiltPlot, built_plots


def _no_project() -> None:
    return None


class OpenedRun:
    """Owns the opened run: its folder, the pieces its card is worded from, the plots and
    the log. It publishes through `publish(opened=..., plots=..., log=...)` and
    `renew_plots(entries)`; `project()` says which project is open (whether the run is in it)."""

    def __init__(
        self,
        context: AppContext,
        parent: QObject,
        project: Callable[[], Path | None],
        publish: Callable[..., None],
        renew_plots: Callable[[list[dict[str, Any]]], None],
    ) -> None:
        self._context = context
        self._parent: QObject | None = parent  # the plots' parent
        self._project = project
        self._publish = publish
        self._renew_plots = renew_plots
        self.view: dict[str, Any] = {}  # what is published as `opened`
        self.log: list[Any] = []
        self.folder: Path | None = None
        self.record: Mapping[str, Any] = {}  # the opened run's, as read
        # another number for each run opened: its folder changes with a new name
        self._visit = 0
        self._opening: Path | None = None  # the run an open job in flight reads
        self._name = ""  # the opened run's name as recorded, and its parts
        self._name_parts: Mapping[str, object] = {}
        self._title: object = ""  # the experiment's name in the record
        self._parameters: list[dict[str, Any]] = []  # as read: label = name
        self._choices: dict[str, Mapping[str, object]] = {}
        self._declared: list[ParamSpec] = []  # an analysis result's
        self._analyses: list[dict[str, Any]] = []  # the analyses of the opened run
        self._plots: list[BuiltPlot] = []

    @property
    def opening(self) -> Path | None:
        """The run an open job in flight reads, or None."""
        return self._opening

    def start_opening(self, path: Path) -> None:
        """An open job for `path` is launched."""
        self._opening = path

    def stop_opening(self) -> None:
        """The open job in flight failed: no run is being opened."""
        self._opening = None

    # Opening.

    def place(self, folder: Path) -> dict[str, Any]:
        """Where the opened run is: its project's folder name, and whether the open one."""
        return {"project": folder.parent.name, "here": folder.parent == self._project()}

    def read(self, found: Any) -> None:
        """An open job ended: show what it read."""
        if self._opening is not None:  # opened, not only read again
            self._visit += 1
        self._opening = None
        self._drop_plots()
        self._plots = [built for spec in found["plots"] for built in self._feed(spec)]
        self._title = found["opened"]["title"]
        self._name = found["opened"]["name"]
        self._name_parts = found["opened"]["nameParts"]
        self._parameters = found["opened"]["parameters"]
        self._declared = found["declared"]
        self._choices = found["choices"]
        self._analyses = found["analyses"]
        self.folder = Path(found["opened"]["folder"])
        self.record = found["record"]
        self.log = found["log"]
        self.view = {
            **{k: v for k, v in found["opened"].items() if k != "nameParts"},
            **self._worded(),
            **self.place(self.folder),
            "visit": self._visit,
        }
        self._publish(opened=self.view, plots=self._entries(), log=self.log)

    def clear(self) -> None:
        """Leave the opened run (the caller has dropped the open job)."""
        self._opening = None
        if not (self.view or self._plots or self.log):
            return
        self.folder, self._analyses = None, []
        self._drop_plots()
        self.view, self.log = {}, []
        self._publish(opened={}, plots=[], log=[])

    def release(self) -> None:
        """Forget the run, its plots and the bridge it called, without publishing."""
        self._plots = []
        self._opening = self.folder = None
        self._analyses, self._declared, self.log = [], [], []
        self.view, self.record = {}, {}
        self._parent = None
        self._project = _no_project
        self._publish = self._renew_plots = _nothing

    # What changes the card.

    def move_into(self) -> None:
        """The open project changed: the opened run is, or is not, in it now."""
        if not self.view or self.folder is None:
            return
        place = self.place(self.folder)
        if any(self.view.get(key) != value for key, value in place.items()):
            self._update(**place)

    def relabel(self, rebuild_rows: Callable[[], None]) -> None:
        """The app's language changed: the plots' column names, and (after `rebuild_rows`)
        the card's words, in it."""
        if self._plots:
            for built in self._plots:
                built.relabel(self._context.language)
            # series' labels and title words follow, in feeds too
            self._renew_plots(self._entries())
        rebuild_rows()
        if self.view and any(
            self.view.get(key) != value for key, value in self._worded().items()
        ):
            self._update(**self._worded())

    def with_notes(self, folder: Path, text: str) -> None:
        if self.folder == folder:
            self._update(notes=text)

    def with_details(self, record: Mapping[str, Any]) -> None:
        """What a person writes in the record, read again (nothing is told when it is the same)."""
        self.record = record
        self._name = str(record.get("name") or "")
        self._name_parts = name_parts_of(record)
        self._update(
            name=self._shown_name(),
            sample=str(record.get("sample") or ""),
            notes=str(record.get("notes") or ""),
        )

    def with_exports(self, folder: Path) -> None:
        if self.folder == folder:
            self._update(exports=_exports_of(folder))

    def follow(self, moves: Mapping[Path, Path], fields: Mapping[str, str]) -> None:
        """Runs went to new folders (`fields` changed): the opened one follows."""
        opened = self.folder
        if opened is None or opened not in moves:
            return
        new = moves[opened]
        self.folder = new
        if "name" in fields:
            self._name = fields["name"]
            self._name_parts = fields.get("name_parts", self._name_parts)
        self._update(
            **{
                "folder": str(new),
                "folderName": new.name,
                "exports": _exports_of(new),
                **self.place(new),
                **{k: v for k, v in fields.items() if k != "name_parts"},
                "name": self._shown_name(),
            }
        )

    # Plots.

    def _feed(self, item: dict[str, Any]) -> list[BuiltPlot]:
        built = built_plots(
            item["spec"],
            item["labels"],
            item["units"],
            self._context.language,
            self._parent,
        )
        for each in built:
            each.append_columns(item["columns"])
            each.flush()  # a saved run is drawn at once
        return built

    def _entries(self) -> list[dict[str, Any]]:
        return [built.entry() for built in self._plots]

    def _drop_plots(self) -> None:
        for built in self._plots:
            built.delete()
        self._plots = []

    # The card's words, in the app's language.

    def _update(self, **fields: Any) -> None:
        self.view = {**self.view, **fields}
        self._publish(opened=self.view)

    def _worded(self) -> dict[str, Any]:
        return {
            "name": self._shown_name(),
            "title": self._shown_title(),
            "analyses": self._shown_analyses(),
            "parameters": self._shown_parameters(),
            **self._shown_headings(),
        }

    def _shown_parameters(self) -> list[dict[str, Any]]:
        """The parameters card: labels and headings (`_labelled_parameters`), a recorded choice
        worded as its declared label in the app's language."""
        language = self._context.language
        return [
            _worded_choice(item, self._choices.get(item["name"]), language)
            for item in self._labelled_parameters()
        ]

    def _labelled_parameters(self) -> list[dict[str, Any]]:
        """The opened run's parameters; an analysis result's carry the labels and headings its
        analysis declares, in the app's language (an experiment's are labelled by the screen)."""
        language = self._context.language
        specs = {spec.name: spec for spec in self._declared}
        return [
            {
                **item,
                "label": say(specs[item["name"]].label, language) or item["name"],
                "heading": heading_name(specs[item["name"]].heading),
            }
            if item["name"] in specs
            else item
            for item in self._parameters
        ]

    def _shown_headings(self) -> dict[str, list[dict[str, Any]]]:
        """`{"headings": ...}` of an opened analysis result's parameters, as its form has them
        (nothing for a run that has none: an experiment's card is flat)."""
        language = self._context.language
        found: dict[str, dict[str, Any]] = {}
        for spec in self._declared:
            name = heading_name(spec.heading)
            if name and name not in found:
                found[name] = {
                    "name": name,
                    "label": say(spec.heading, language) or name,
                    "folded": False,
                }
            if name and spec.folded:
                found[name]["folded"] = True
        return {"headings": list(found.values())} if found else {}

    def _shown_name(self) -> str:
        """The opened run's name: an analysis result's in the app's language."""
        return analysis_name(self._name, self._name_parts, self._context.language)

    def _shown_title(self) -> str:
        return say(self._title, self._context.language)

    def _shown_analyses(self) -> list[dict[str, Any]]:
        """The analyses read for the opened run, each experiment's name in the app's language."""
        language = self._context.language
        return [
            {
                **{
                    key: value
                    for key, value in item.items()
                    if key not in ("experiment", "nameParts")
                },
                "title": say(item["experiment"], language),
                "name": analysis_name(item["name"], item["nameParts"], language),
            }
            for item in self._analyses
        ]
