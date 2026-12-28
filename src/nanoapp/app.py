"""Entry point of the NanoApp shell.

Importing this module creates no application and loads no QML; `create` and `main` do both.
"""

import functools
import gc
import logging
import os
import sys
import threading
import time
import weakref
from collections.abc import Iterable, MutableMapping, Sequence
from dataclasses import dataclass, field, fields
from pathlib import Path
from types import FunctionType, MethodType
from typing import TYPE_CHECKING, Any

from nanoapp_core.names import system_folders
from nanoapp_core.settings import setup_app_log

from nanoapp._shipped import app_plugin_folders, author_root, register_shipped

if TYPE_CHECKING:
    from nanoapp.bridges import AppContext

log = logging.getLogger("nanoapp.app")

# Qt objects may only be destroyed on the GUI thread, and a PySide wrapper is destroyed when Python's cyclic
# collector frees it. The collector runs on whichever thread happens to allocate (the bridge's and the core's
# instruments threads included), where destroying a QObject can wait for a lock the GUI thread holds while it waits
# for the interpreter: a deadlock that freezes the window. So while an app runs the automatic collector is off
# and the app collects, on the GUI thread, from a timer: the young generations every `GC_INTERVAL_MS` and
# everything every `GC_FULL_EVERY` ticks.
GC_INTERVAL_MS = 1000
GC_FULL_EVERY = 30

_gc_users = (
    0  # the apps that run now: the collector is restored when the last one closes
)
_gc_was_enabled = True
_threads_before: set[threading.Thread] = (
    set()
)  # the threads there were before the first app started
THREAD_WAIT = 2.0  # seconds `Running.close()` gives the threads the app started to end


class _Collector:
    """Turns the automatic collector off and collects from a timer on the GUI thread, until `stop()`."""

    def __init__(self) -> None:
        global _gc_users, _gc_was_enabled
        if _gc_users == 0:
            _gc_was_enabled = gc.isenabled()
            _threads_before.clear()
            _threads_before.update(threading.enumerate())
            gc.disable()
        _gc_users += 1
        self._stopped = False
        self._ticks = 0
        self._timer: Any = None

    def start(self) -> None:
        """Start the timer: call it on the GUI thread, once the application exists."""
        from PySide6.QtCore import QTimer

        self._timer = QTimer()
        self._timer.setInterval(GC_INTERVAL_MS)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def _tick(self) -> None:
        self._ticks += 1
        if self._ticks % GC_FULL_EVERY == 0:
            gc.collect()
        else:
            gc.collect(1)

    def pause(self) -> None:
        """Stop collecting from the timer and free it at once, here on the GUI thread; safe twice.

        The timer is deleted now, not with `deleteLater()`: a deferred delete leaves the timer with two
        owners' bookkeeping (a wrapper kept alive by Qt until an event runs) while the window goes.
        """
        timer, self._timer = self._timer, None
        if timer is not None:
            timer.stop()

    def stop(self, resume: bool = True) -> None:
        """Pause, collect once more here and give the collector back as it was; safe twice.

        The automatic collector comes back only when `resume` and when no thread the app started is still
        alive: a collection that runs on such a thread could free a Qt wrapper there. If one is stuck the
        collector stays off, and the log says so.
        """
        global _gc_users
        if self._stopped:
            return
        self._stopped = True
        self.pause()
        gc.collect()
        _gc_users -= 1
        if _gc_users > 0 or not (resume and _gc_was_enabled):
            return
        left = _threads_left()
        if left:
            log.error(
                "Threads of the app are still alive, the automatic garbage collector stays off: %s",
                ", ".join(t.name for t in left),
            )
            return
        gc.enable()


def _threads_left() -> list[threading.Thread]:
    """The threads started since the first app that are alive after `THREAD_WAIT` seconds at most."""
    me = threading.current_thread()
    mine = [
        t for t in threading.enumerate() if t not in _threads_before and t is not me
    ]
    deadline = time.monotonic() + THREAD_WAIT
    for thread in mine:
        thread.join(max(0.0, deadline - time.monotonic()))
    return [t for t in mine if t.is_alive()]


QML_DIR = Path(__file__).resolve().parent / "qml"
I18N_DIR = Path(__file__).resolve().parent / "i18n"


@dataclass
class Running:
    """The pieces of a running app: keep it alive as long as the window is used.

    `window` is None when the QML did not load; `warnings` then holds why. The engine's
    warnings go on being collected after loading.
    """

    app: Any
    engine: Any
    bridges: Any
    window: Any
    warnings: list[str] = field(default_factory=list)
    log_handler: Any = None
    _closed: bool = field(default=False, repr=False)
    _gate: Any = field(default=None, repr=False)
    _collector: Any = field(default=None, repr=False)

    def close(self, *, resume_gc: bool = True, run_wait: float | None = None) -> None:
        """Close the window, remove the translator and let the engine go.

        Safe to call twice and after a failed load. Whatever fails on the way, the collector is dealt with.
        The order is the point, with the automatic collector off throughout and everything on the GUI thread:
        the timer stops; the instruments are shut down and its threads joined; the window and the engine are
        deleted for real and the deferred deletes run; the bridges are deleted and cut loose so
        that reference counting frees them right here (`_delete_bridges`); one collection runs; the deferred deletes run once
        more. Only then does the automatic collector come back (`resume_gc` False: never, for a process
        that is ending), and only if no thread of the app is left. A collection earlier, or on another
        thread, could free the wrapper of an object Qt is about to delete, and the object would go twice.
        """
        collector = self._collector
        try:
            if collector is not None:
                collector.pause()
            try:
                if self.bridges is not None:
                    _hand_over(self.window)  # a quit that did not ask (a signal, tests)
                    self.bridges.close() if run_wait is None else self.bridges.close(
                        run_wait
                    )
                    # The window's own close went through the gate (asking, stopping, the
                    # sheets): nothing is going by now. A run still going (`--check`, a signal,
                    # tests) gets `run_wait` s (RUN_WAIT, 10 s), is then abandoned by force, and
                    # the live instruments close after it: outputs to zero, workers ended, threads joined.
            finally:  # a set of instruments that would not close does not keep the window and the engine alive
                self._delete_window_and_engine()
        finally:
            if collector is not None:
                self._collector = None
                collector.stop(
                    resume_gc
                )  # one collection here, then the collector as it was
        _flush_deletes()

    def _delete_window_and_engine(self) -> None:
        if self.window is not None:
            self.window.close()
            self.window.deleteLater()
            self.window = None
        if self._closed:
            return
        self._closed = True
        if self.log_handler is not None:
            logging.getLogger("nanoapp").removeHandler(self.log_handler)
            self.log_handler.close()
            self.log_handler = None
        if self.bridges is not None:
            self.bridges.language.close()
        self.engine.deleteLater()
        _flush_deletes()
        self.engine = None
        self._gate = None
        bridges, self.bridges = self.bridges, None
        if bridges is not None:
            _delete_bridges(getattr(bridges, each.name) for each in fields(bridges))
        del bridges
        _flush_deletes()


# The packages whose objects are a bridge's own parts.
_PARTS = tuple(f"nanoapp.bridges.{name}." for name in ("instruments", "run", "runs"))


def _delete_bridges(bridges: Iterable[Any]) -> None:
    """The one rule for letting bridges go, after their `shutdown()` and the engine.

    First every bridge's Qt object is deleted, here on the GUI thread, its children (timers, plot
    feeds, relay) with it: nothing of Qt then calls into a bridge, and no name of it that outlives
    this (a log record's traceback: pytest keeps them until the test ends, and CI aborted there)
    can take a child down later, on another thread or against a shiboken table that has moved on.
    Then each drops all it holds, and its parts the functions they were given, so that what is
    left is freed by reference counting and not by a collection. A part's data stays: a late
    call from a core thread into a part finds it whole and calls nothing. A bridge itself
    holds nothing more: it stays shut (its guarded actions do nothing, its other methods fail
    as on any deleted object), and a job's thread must have taken what it needs before it began.

    Only what something outside the bridges holds is cut by name, in a `release()`.
    """
    import shiboken6
    from PySide6.QtCore import QObject

    gone = [bridge for bridge in bridges if bridge is not None]
    for bridge in gone:
        if release := getattr(bridge, "release", None):
            release()
    for bridge in gone:
        if isinstance(bridge, QObject) and shiboken6.isValid(bridge):
            shiboken6.delete(bridge)
    seen: set[int] = set()
    for bridge in gone:
        _cut_parts(bridge, seen)
        vars(bridge).clear()


def _cut_parts(owner: Any, seen: set[int]) -> None:
    """Replace the functions each part of `owner` holds, and its parts' parts, by `nothing` (a
    part's `_is_shut` by `yes`)."""
    for part in list(vars(owner).values()):
        if not type(part).__module__.startswith(_PARTS) or id(part) in seen:
            continue
        if not (held := getattr(part, "__dict__", None)):
            continue
        seen.add(id(part))
        _cut_parts(part, seen)
        for name, value in list(held.items()):
            if isinstance(value, (FunctionType, MethodType, functools.partial)):
                held[name] = _yes if name == "_is_shut" else _nothing


def _nothing(*args: Any, **kwargs: Any) -> None:
    """What a cut part calls in place of a bridge's callables."""


def _yes() -> bool:
    return True


# Deleting an object deletes its children, which can post deletes of their own: a few rounds reach the end.
FLUSH_ROUNDS = 4


def _flush_deletes() -> None:
    """Run the deferred deletes now, here on the GUI thread, a few rounds so that those posted by the
    first are run too."""
    from PySide6.QtCore import QCoreApplication, QEvent

    for _ in range(FLUSH_ROUNDS):
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


_gate_class: Any = None


# A property of the window while a signal closes it: the close goes on whatever a field answers.
_FORCED = "forcedClose"


def _close_window(window: Any, forced: bool) -> None:
    """Close `window`; `forced` for a signal's close (`_FORCED`)."""
    target = window()
    if target is None:
        return
    target.setProperty(_FORCED, forced)
    try:
        target.close()
    finally:  # the next close asks for itself
        target.setProperty(_FORCED, False)


def _close_later(window: Any, forced: bool) -> None:
    """Close `window`, not inside the close event that may have asked: Qt does not close from within it."""
    from PySide6.QtCore import QTimer

    QTimer.singleShot(0, functools.partial(_close_window, window, forced))


def _make_gate_class() -> Any:
    """The close gate's class, made once: made per call it would hold the instruments in a cycle of its own
    (the class, its methods and their closures), which only a collection could free."""
    global _gate_class
    if _gate_class is None:
        from PySide6.QtCore import QEvent, QObject

        class Gate(QObject):
            def __init__(self, window: Any, gate: Any) -> None:
                super().__init__(window)
                self._window = weakref.ref(window)
                self._ask = gate

            def eventFilter(self, watched: Any, event: Any) -> bool:
                if self._mouse_button(watched, event):
                    return True
                if event.type() != QEvent.Type.Close:
                    return False
                forced = bool(watched.property(_FORCED))
                later = functools.partial(_close_later, self._window, forced)
                if not self._ask(later, True):
                    return False
                event.ignore()
                return True

            def _mouse_button(self, window: Any, event: Any) -> bool:
                """The mouse's back button is Esc and its forward button the Forward key,
                through the same gates: QML never sees them under a modal overlay, so they
                are turned into keys here."""
                from PySide6.QtCore import QCoreApplication, Qt
                from PySide6.QtGui import QKeyEvent

                kind = event.type()
                if kind not in (
                    QEvent.Type.MouseButtonPress,
                    QEvent.Type.MouseButtonRelease,
                ):
                    return False
                key = {
                    Qt.MouseButton.BackButton: Qt.Key.Key_Escape,
                    Qt.MouseButton.ForwardButton: Qt.Key.Key_Forward,
                }.get(event.button())
                if key is None:
                    return False
                if kind == QEvent.Type.MouseButtonPress:
                    for key_kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
                        press = QKeyEvent(key_kind, key, Qt.KeyboardModifier.NoModifier)
                        QCoreApplication.sendEvent(window, press)
                return True

        _gate_class = Gate
    return _gate_class


def _hand_over(window: Any) -> bool:
    """Hand over what is typed in `window` and not left yet; False when refused or it failed."""
    try:
        return window is None or window.commitTyped()
    except Exception:
        log.exception("What was typed was not handed over")
        return False


def _ask_to_leave(window: Any, gate: Any, change: Any, hold: bool = False) -> bool:
    """Where every way out begins (the window's close, the update, leaving the project or the user):
    what is typed and not left yet is handed over first. When that is refused `change` is not made:
    the window stays as it is, the refusal shown (True, as when the way out waits). Not for a
    signal's close (`_FORCED`), which goes on after a refusal or an error."""
    target = window()
    if not _hand_over(target) and not target.property(_FORCED):
        return True
    return gate(change, hold)


def _close_gate(window: Any, ask: Any) -> Any:
    """Hold a close request of `window` while a live instruments are open, until it has closed safely.

    `ask` is the Run bridge's gate: a run going or entries waiting are asked about first
    (`Run.leaving`), then the request is the instruments' pending change, so asking again is the same
    request; a close that leaves channels not safe keeps the window open (`leaveStuck`) until
    `leaveAnyway()`.
    """
    gate = _make_gate_class()(window, ask)
    window.installEventFilter(gate)
    return gate


def _system_dialogs(
    env: MutableMapping[str, str], platform: str = sys.platform
) -> None:
    """On Linux, file and folder pickers are the desktop's own, through its file-chooser portal.

    Qt asks the platform theme for native dialogs. PySide6 ships no KDE theme, so on KDE (and any
    desktop but GNOME) Qt drew its own QML picker instead. The xdg-desktop-portal theme asks the
    desktop's portal, which KDE, GNOME and the others provide; where there is none Qt falls back to
    its own picker as before. A theme already chosen in the environment, and the off-screen
    platform of tests, are left alone. Call before the application is made.
    """
    if not platform.startswith("linux") or env.get("QT_QPA_PLATFORMTHEME"):
        return
    if env.get("QT_QPA_PLATFORM", "") in ("offscreen", "minimal"):
        return
    env["QT_QPA_PLATFORMTHEME"] = "xdgdesktopportal"


def _on_signals(running: Running) -> Any:
    """Ctrl+C in the terminal (SIGINT), or SIGTERM, closes the window as its close button does, but for a
    refused field, which does not keep it: a run going is asked about and the instruments close safely. A
    second one quits at once (`exit`: the window can refuse a `quit`); `Running.close` then gives a run still going RUN_WAIT s and puts the outputs to zero.

    Qt's event loop runs in C++, where Python never sees a signal until some Python code runs: a timer
    hands control back to Python five times a second. Returns the function that puts the previous
    handlers back.
    """
    import signal

    from PySide6.QtCore import QCoreApplication, QTimer

    numbers = [signal.SIGINT] + ([signal.SIGTERM] if hasattr(signal, "SIGTERM") else [])
    before = {number: signal.getsignal(number) for number in numbers}
    asked: list[int] = []

    def act() -> None:
        if asked or running.window is None:
            print("nanoapp: quitting now", file=sys.stderr, flush=True)
            running.app.exit(0)
            return
        asked.append(1)
        print(
            "nanoapp: closing (press Ctrl+C again to quit now)",
            file=sys.stderr,
            flush=True,
        )
        _close_window(weakref.ref(running.window), True)

    def handle(_number: int, _frame: Any) -> None:
        # Python runs a handler at its next line, which may be inside a QML binding or a
        # paint: closing there pulls objects from under Qt. The event loop does it instead.
        QTimer.singleShot(0, act)

    for number in numbers:
        signal.signal(number, handle)
    timer = QTimer(
        QCoreApplication.instance()
    )  # goes with the application, not after it
    timer.timeout.connect(lambda: None)
    timer.start(200)

    def restore() -> None:
        timer.stop()
        for number, handler in before.items():
            signal.signal(number, handler)

    return restore


def _name_window(window: Any) -> None:
    """Windows taskbar: name the window and tell how to relaunch it (nothing elsewhere).

    The command is the one `--shortcuts` writes into its links, minus the console window: it
    starts this install whatever its kind (a gui script, the zip's launcher or the interpreter).
    """
    if sys.platform != "win32":
        return
    from nanoapp import identity, shortcuts

    try:
        command = shortcuts.relaunch_command()
        icon = shortcuts._windows_icon(shortcuts.default_folders("windows"))
    except Exception:  # a name that does not show is no reason not to start
        logging.getLogger("nanoapp.identity").warning(
            "no relaunch command", exc_info=True
        )
        return
    identity.name_window(window, command, icon if icon.is_file() else None)


def _load_window(engine: Any) -> list[Any]:
    """Load the main window into `engine`: its root objects, none when the QML did not load."""
    engine.loadFromModule("NanoApp.Screens", "Main")
    return list(engine.rootObjects())


def _await_screens(app: Any, window: Any) -> None:
    """Let the window make every screen (QML does it in the turn after the window): a whole window."""
    from PySide6.QtCore import QElapsedTimer

    clock = QElapsedTimer()
    clock.start()
    while not window.property("screensBuilt") and not clock.hasExpired(10_000):
        app.processEvents()


def _create(
    context: AppContext | None = None,
    *,
    qml_dir: Path | None = None,
    i18n_dir: Path | None = None,
    splash: bool = False,
    early: bool = False,
) -> Running:
    """Make the application, the engine, the bridges and load the main window.

    With a `context` given nothing outside it is read or written. An application that
    exists already is reused. With `early` the main window opens as soon as the application exists, at
    its saved size, showing the logo, before the fonts and the bridges; the screens are made in it
    afterwards, and the first one only before the logo goes (R12). `splash` shows the logo over a
    window made whole.
    """
    from PySide6.QtGui import QGuiApplication, QIcon
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuickControls2 import QQuickStyle
    from PySide6.QtWidgets import QApplication

    from nanoapp import fonts, identity, logo
    from nanoapp.bridges import AppContext, register
    from dataclasses import replace

    from nanoapp.bridges.shell import window_size
    from nanoapp.icons import IconProvider

    # The log first, so that what loading the settings finds is written down too.
    real_start = context is None  # a given context: nothing outside it is read or asked
    if context is None:
        folders = system_folders()
        log_handler = setup_app_log(folders.logs)
    else:
        log_handler = setup_app_log(context.folders.logs)
    app = QGuiApplication.instance()
    if app is None:
        if real_start:
            _system_dialogs(os.environ)
        QQuickStyle.setStyle("Basic")
        # a QApplication, not a QGuiApplication: the tray icon that shows the notifications
        # (`bridges/notifier.py`) is a widgets class.
        identity.before_app()  # the name: read by the system as the application starts
        app = QApplication([sys.argv[0] if sys.argv else "nanoapp"])
    if context is None:
        context = AppContext.load(folders)
        context.author_root = author_root()
    app.setWindowIcon(QIcon(str(logo.BRAND_DIR / "mark.svg")))
    engine = QQmlApplicationEngine()
    warnings: list[str] = []
    engine.warnings.connect(lambda found: warnings.extend(w.toString() for w in found))
    engine.addImportPath(str(qml_dir or QML_DIR))
    engine.addImageProvider("icons", IconProvider())
    if real_start and context.settings.window is not None:
        # a size saved on a larger screen opens no larger than this one; the file keeps it until
        # the window is resized, so the larger screen still gets it back
        fitted = window_size(context.settings.window)
        if fitted != context.settings.window:
            context.settings = replace(context.settings, window=fitted)
    width, height = window_size(context.settings.window)  # no larger than the screen
    engine.setInitialProperties(
        {
            "splash": splash or early,
            "firstStart": not context.settings.intro_seen,
            "live": not early,  # the bridges are not registered yet: the window touches none
            "staged": early,
            "startWidth": width,
            "startHeight": height,
        }
    )
    pump = (
        app.processEvents if early else (lambda: None)
    )  # the logo draws between the steps
    if early:
        fonts.load_brand()  # the wordmark's own face, before it is drawn
        _load_window(engine)
        pump()
    # The bridges live as long as the engine: QML holds their singletons.
    fonts.load()  # before the bridges, which choose the family from it
    pump()
    bridges = register(context, i18n_dir or I18N_DIR, engine)
    bridges.shell.apply_font()  # the application font starts as the setting says
    pump()
    roots = engine.rootObjects() if early else _load_window(engine)
    window = roots[0] if roots else None
    if early and window is not None:
        window.setProperty("live", True)  # the bridges are there: the screens are made
    elif window is not None:
        _await_screens(app, window)
    running = Running(app, engine, bridges, window, warnings, log_handler)
    if real_start and running.window is not None:
        _name_window(running.window)
    if real_start and bridges.health is not None:
        bridges.health.start()  # a job: the window is not held, an offline machine is silent
    if running.window is not None:
        ask = functools.partial(
            _ask_to_leave, weakref.ref(running.window), bridges.run.gate
        )
        running._gate = _close_gate(running.window, ask)
        bridges.shell.gate = ask
        if bridges.health is not None:
            bridges.health.gate = ask
    return running


def create(
    context: AppContext | None = None,
    *,
    qml_dir: Path | None = None,
    i18n_dir: Path | None = None,
    splash: bool = False,
    early: bool = False,
) -> Running:
    """Make the application, the engine and the bridges and load the main window.

    With `context` given nothing outside it is read or written. An application that exists already is
    reused. The automatic garbage collector is off until `Running.close()` (see `GC_INTERVAL_MS`).
    """
    register_shipped()  # before any bridge looks for a plugin
    collector = _Collector()  # before anything makes a thread
    try:
        running = _create(
            context, qml_dir=qml_dir, i18n_dir=i18n_dir, splash=splash, early=early
        )
        collector.start()
    except BaseException:
        collector.stop()
        raise
    running._collector = collector
    return running


def _fail(text: str) -> int:
    print(text, file=sys.stderr)
    return 1


def _shortcuts(rest: list[str]) -> int:
    """`--shortcuts [remove]`: make the icons of this install, or take them away."""
    from nanoapp import shortcuts

    if rest not in ([], ["remove"]):
        return _fail("usage: nanoapp --shortcuts [remove]")
    system = shortcuts.system_name()
    try:
        if rest:
            for path in shortcuts.remove(
                system=system, folders=shortcuts.default_folders(system)
            ):
                print(f"removed {path}")
            return 0
        reason = shortcuts.refusal()
        if reason:
            return _fail(reason)
        for path in shortcuts.make(
            system=system,
            launcher=shortcuts.launcher(),
            folders=shortcuts.default_folders(system),
        ):
            print(f"wrote {path}")
    except (OSError, ValueError) as error:
        return _fail(f"shortcuts: {error}")
    return 0


_ALONE = (
    "Without a command, NanoApp opens its window. Options without a command: --version; "
    "--check (load the window and end); --self-test (a simulated run, from start to end); "
    "--shortcuts (make the shortcuts of the app), --shortcuts remove."
)


def _commands(args: list[str]) -> int | None:
    """The commands that need no window, run before any is made; None when `args` has none."""
    # A first word is a command of the core, or a mistake it names. A system adds options and
    # whole paths (a file dropped on the program), which open the window.
    helps = args[:1] in (["-h"], ["--help"])
    if helps or (args and not args[0].startswith("-") and not os.path.isabs(args[0])):
        from nanoapp_core import cli

        cli.utf8_streams()
        folders = app_plugin_folders(system_folders().settings)
        return cli.main(args, plugins=folders, program="nanoapp", epilog=_ALONE)
    if "--version" in args:
        from nanoapp import __version__

        print(f"NanoApp {__version__}")
        return 0
    if "--self-test" in args:
        from nanoapp import selftest

        def say(line: str) -> None:
            failed = line.startswith("self-test failed")
            print(line, file=sys.stderr if failed else sys.stdout, flush=True)

        return selftest.run(out=say)
    if "--shortcuts" in args:
        at = args.index("--shortcuts")
        return _shortcuts(args[at + 1 :])
    return None


def main(argv: Sequence[str] | None = None) -> int:
    """Run the app. `--check` loads the window and returns at once, without an event loop.

    `nanoapp new`, `nanoapp run` and the core's other commands go to `nanoapp_core.cli` on the
    app's plugins, without a window.
    `--version`, `--shortcuts [remove]` and `--self-test` do their one thing and return 0, or 1 with a
    line on stderr, before any window or application exists.
    """
    args = list(sys.argv[1:] if argv is None else argv)
    done = _commands(args)
    if done is not None:
        return done
    check = "--check" in args
    if check:
        args.remove("--check")
    # NANOAPP_QML_DIR points the app at another QML folder. Only tests use it.
    qml_dir = Path(os.environ.get("NANOAPP_QML_DIR") or QML_DIR)
    running = create(qml_dir=qml_dir, early=not check)
    if running.window is None:
        print("\n".join(running.warnings) or "the QML did not load", file=sys.stderr)
        running.close()
        return 1
    try:
        if check:
            return 0
        restore = _on_signals(running)
        try:
            return running.app.exec()
        finally:
            restore()
    finally:
        running.close()  # the instruments end, the window and the engine go, the collector comes back
