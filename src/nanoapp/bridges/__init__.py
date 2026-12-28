"""The bridges between the QML window and the core: the only Python the QML talks to.

They hold no visible text. A slot that fails emits ``failed(code, detail)`` and changes
nothing; the QML turns the code into a translated sentence.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from itertools import count
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject
from PySide6.QtQml import QJSValue, QQmlEngine, qmlRegisterSingletonType

from nanoapp.bridges.analyses import Analyses
from nanoapp.bridges.authors import Authors
from nanoapp.bridges.instruments import Instruments
from nanoapp.bridges.compare import Compare
from nanoapp.bridges.context import AppContext, log
from nanoapp.bridges.experiments import Experiments
from nanoapp.bridges.finder import Finder
from nanoapp.bridges.health import Health
from nanoapp.bridges.language import Language
from nanoapp.bridges.navigator import Navigator
from nanoapp.bridges.notifier import Notifier
from nanoapp.bridges.plugins import Plugins
from nanoapp.bridges.projects import Projects
from nanoapp.bridges.queue import Queue
from nanoapp.bridges.run import Run
from nanoapp.bridges.run.connections import ExperimentConnections
from nanoapp.bridges.runs import Runs
from nanoapp.bridges.settings import Settings
from nanoapp.bridges.shell import Shell
from nanoapp.bridges.users import Users

from nanoapp.formatqml import register_type as register_format
from nanoapp.plot import PlotFeed, register_type

__all__ = [
    "Analyses",
    "AppContext",
    "Authors",
    "Instruments",
    "Bridges",
    "Experiments",
    "PlotFeed",
    "Plugins",
    "Queue",
    "Run",
    "Runs",
    "register",
]

URI = "NanoApp.Bridge"

# The bridges each engine was given, by the token `register` stamps on the engine. The QML singleton types are
# registered once per process (see `_register_types`); their factory looks the engine up here.
# The plot feed is no singleton: a plain creatable type, registered when this package is imported.
register_type()
register_format()  # `Format`: stateless, one for every engine
_by_engine: dict[int, dict[str, QObject]] = {}
_tokens = count(1)
TOKEN = "nanoappBridgesToken"
WARNED = "nanoappBridgesWarned"
_types_registered = False
# PySide keeps no reference to a factory: a collected one is a segfault at the first use.
_factories: list[Callable[[Any], Any]] = []


@dataclass
class Bridges:
    """The bridges, kept alive together."""

    shell: Shell
    users: Users
    projects: Projects
    settings: Settings
    language: Language
    finder: Finder
    instruments: Instruments
    runs: Runs
    experiments: Experiments
    run: Run
    queue: Queue
    notifier: Notifier | None = None
    plugins: Plugins | None = None
    health: Health | None = None
    analyses: Analyses | None = None
    compare: Compare | None = None
    navigator: Navigator | None = None
    experimentconnections: ExperimentConnections | None = None
    authors: Authors | None = None

    def close(self, run_wait: float | None = None) -> None:
        """Wait for the runs' jobs, end a going run (for about `run_wait` seconds at most), close the
        live instruments and wait for it: no worker process outlives the app."""
        try:
            self._end_work(run_wait)
        finally:  # last, when no worker holds a copy; also after a bridge that failed
            if self.authors is not None:
                self.authors.shutdown()

    def _end_work(self, run_wait: float | None) -> None:
        """Shut each bridge down in turn. One that fails is logged and does not skip a later one,
        the instruments above all; the first error is raised at the end."""
        wait = () if run_wait is None else (run_wait,)
        first: Exception | None = None
        order = "health plugins analyses compare runs instruments experiments run queue"
        for name in order.split():
            bridge = getattr(self, name)
            if bridge is None:
                continue
            try:
                bridge.shutdown(*(wait if name == "instruments" else ()))
            except Exception as error:
                log.exception("The %s bridge did not shut down", name)
                first = first or error
        if first is not None:
            try:
                raise first
            finally:  # its traceback holds this frame: no cycle is left behind
                first = None


def _factory(name: str) -> Callable[[Any], Any]:
    """The singleton factory of one bridge: the object `register` attached to the asking engine."""

    def make(engine: Any) -> Any:
        bridge = _by_engine.get(engine.property(TOKEN), {}).get(name)
        if bridge is None:
            if not engine.property(WARNED):
                engine.setProperty(WARNED, True)
                log.warning(
                    "This QML engine has no bridges; call "
                    "nanoapp.bridges.register(context, i18n_dir, engine) before loading QML."
                )
            return QJSValue()
        return engine.newQObject(bridge)

    return make


def _register_types() -> None:
    """Register the singleton types, once per process.

    Never use `qmlRegisterSingletonInstance` or the typed `qmlRegisterSingletonType` here: PySide
    registers those under the metatype of `QObject*`, and once any QQmlEngine exists that makes
    every later engine refuse `Item { Connections { } }`, `Popup` and the like ("Cannot assign
    object of type ... to list property data; expected QObject"). The untyped form with a factory
    does not touch it and gives each engine its own objects.
    """
    global _types_registered
    if _types_registered:
        return
    for name in _NAMES:
        _factories.append(_factory(name))
        qmlRegisterSingletonType(URI, 1, 0, name, _factories[-1])
    _types_registered = True


_NAMES = (
    "Shell",
    "Users",
    "Projects",
    "Settings",
    "Language",
    "Finder",
    "Instruments",
    "Runs",
    "Experiments",
    "Run",
    "Queue",
    "Notifier",
    "Plugins",
    "Health",
    "Analyses",
    "Compare",
    "Navigator",
    "ExperimentConnections",
)


def _follow_tidying(
    projects: Projects,
    users: Users,
    runs: Runs,
    experiments: Experiments,
    finder: Finder,
    language: Language,
) -> None:
    """What a change of a run or a project does to the other bridges."""
    # The runs bridge learns of a rename of a project it shows (once it knows how).
    renamed = getattr(runs, "project_renamed", None)
    if renamed is not None:
        projects.renamed.connect(renamed)
        projects.trashed.connect(runs.folder_trashed)
        users.trashed.connect(runs.folder_trashed)
    projects.renamed.connect(lambda *_: finder.refresh())

    def done(action: str, *_: str) -> None:
        finder.refresh()
        if action in (
            "move",
            "trash",
        ):  # the projects' run counts, the last experiments
            projects.refresh()
            experiments.refresh()

    runs.done.connect(done)
    runs.refusedProblem.connect(done)  # a move or a trash may have done a part of it
    language.languageChanged.connect(finder.refresh)  # the runs' experiment names


def register(context: AppContext, i18n_dir: Path, engine: Any = None) -> Bridges:
    """Build the bridges, wire them and offer them to QML as ``NanoApp.Bridge`` 1.0 singletons.

    The QML of `engine` sees these bridges; it can be called any number of times, each call with
    its own engine. Without an engine the bridges are built and wired but no QML sees them. The
    caller keeps the returned `Bridges`; the QML engine never deletes them. An engine takes one
    set of bridges only: a second call for the same engine raises `RuntimeError` and changes
    nothing.
    """
    if engine is not None and engine.property(TOKEN) is not None:
        raise RuntimeError(
            "this engine already has bridges: one engine, one set of bridges"
        )
    authors = Authors(context)  # first: no bridge may look at an author's folder itself
    shell = Shell(context)
    users = Users(context, shell)
    projects = Projects(context, shell)
    settings = Settings(context, shell, users)
    language = Language(context, shell, Path(i18n_dir))
    finder = Finder(context, shell, users, projects)
    instruments = Instruments(context, shell, settings, authors=authors)
    runs = Runs(context, shell)
    experiments = Experiments(context, shell, instruments, authors=authors)
    runs.declared_from(experiments)
    run = Run(context, shell, instruments, experiments, runs)
    connections = ExperimentConnections(context, shell, instruments, experiments)
    run.use_connections(connections)
    queue = Queue(context, shell, instruments, experiments, run)
    notifier = Notifier(lambda: context.settings)
    plugins = Plugins(context, instruments, experiments, authors=authors)
    health = Health(context, plugins, instruments)
    analyses = Analyses(context, shell, hub=instruments.hub)
    plugins.analysing = analyses.uses_plugin
    compare = Compare(context, shell)
    navigator = Navigator(
        context, shell, users, settings, instruments, run, experiments, runs
    )
    hub = instruments.hub
    hub.on_result = lambda: bool(
        navigator.screen == "experiment" and run.runShown and run.view["folder"]
    )
    navigator.screenChanged.connect(hub.idle)
    health.gate = run.gate  # the update leaves through the same question as any way out
    _follow_tidying(projects, users, runs, experiments, finder, language)
    analyses.finished.connect(
        lambda *_: runs.reload()
    )  # the result is a record in the list
    authors.changed.connect(experiments.refresh)
    authors.changed.connect(analyses.pluginsChanged)
    authors.changed.connect(plugins.follow)
    plugins.replaced.connect(run.drop_forms)

    def listed(action: str, _: str) -> None:  # a change of the list of folders
        if action in ("addFolder", "create", "forget", "hide", "remove"):
            authors.look()

    plugins.done.connect(listed)
    language.engine = engine
    # the author texts they show, the compare view's axes and legend
    for shown in (instruments, runs, experiments, run, queue, compare, connections):
        language.languageChanged.connect(shown.relabel)
    made = Bridges(
        shell,
        users,
        projects,
        settings,
        language,
        finder,
        instruments,
        runs,
        experiments,
        run,
        queue,
        notifier,
        plugins,
        health,
        analyses,
        compare,
        navigator,
        connections,
        authors,
    )
    if engine is not None:
        _register_types()
        bridges = dict(
            zip(
                _NAMES,
                (
                    shell,
                    users,
                    projects,
                    settings,
                    language,
                    finder,
                    instruments,
                    runs,
                    experiments,
                    run,
                    queue,
                    notifier,
                    plugins,
                    health,
                    analyses,
                    compare,
                    navigator,
                    connections,
                ),
                strict=True,
            )
        )
        for bridge in bridges.values():
            QQmlEngine.setObjectOwnership(
                bridge, QQmlEngine.ObjectOwnership.CppOwnership
            )
        key = next(_tokens)
        engine.setProperty(TOKEN, key)
        _by_engine[key] = bridges
        engine.destroyed.connect(lambda *_: _by_engine.pop(key, None))
    authors.start()  # once every bridge listens
    return made
