"""Runs to compare, written the way the core writes them (M8 step 7b): a transfer curve with `vg`, `i` and
`ig`, swept there and back when asked, so a comparison has something to draw in both directions."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QObject

from nanoapp.bridges.compare import Compare
from nanoapp_core import table
from nanoapp_core.record import RecordWriter

from tests.harness.items import Handle
from tests.harness.screen import Screen
from tests.runs_support import record_of, stamp

COLUMNS = [
    {
        "name": "vg",
        "unit": "V",
        "label": {"en": "Gate voltage", "it": "Tensione di gate"},
    },
    {"name": "i", "unit": "A"},
    {"name": "ig", "unit": "A"},
]
BACK = [0.0, 1.0, 2.0, 1.0, 0.0, 1.0, 2.0, 1.0, 0.0]  # two cycles, there and back
PLOTS = (
    {"x": "vg", "y": "i", "directions": True},
    {"x": "vg", "y": "ig"},
)


def compare_run(
    folder: Path,
    name: str,
    vds: float = 0.1,
    vg: list[float] | None = None,
    plots: tuple = PLOTS,
    scale: float = 1.0,
    **fields: Any,
) -> Path:
    """A finished run named `name` in `folder`: gate `vg` (default `BACK`), current `scale` x 1 nA per
    point, gate leakage a thousandth of it."""
    gate = BACK if vg is None else vg
    fields.setdefault("parameters", (("vds", vds, "V"),))
    record = record_of(
        name=name, plots=plots, started=stamp(0), ended=stamp(1), **fields
    )
    record["columns"] = COLUMNS
    state, ended = record.pop("state"), record.pop("ended")
    folder.mkdir(parents=True, exist_ok=True)
    writer = RecordWriter(folder, record)
    writer.points(
        [
            {"vg": v, "i": scale * 1e-9 * (k + 1), "ig": scale * 1e-12 * (k + 1)}
            for k, v in enumerate(gate)
        ]
    )
    final = writer.close(state=state, ended=ended)
    table.seal(folder, final)
    return folder


# --- CompareView in a window, with the Compare bridge a test made ------------------------------------------

_VIEW = """
import QtQuick
import QtQuick.Controls.Basic
import NanoApp.Screens
import NanoApp.Theme

ApplicationWindow {
    id: win
    width: %(width)d
    height: %(height)d
    color: Theme.surface
    property var ids: []
    property int backs: 0
    Component.onCompleted: Theme.scheme = "%(scheme)s"
    CompareView {
        anchors.fill: parent
        runIds: win.ids
        onBack: win.backs += 1
    }
}
"""
_singleton_made = False


class English(QObject):
    """The `Language` the view's words ask for (`Messages.said`), always English."""

    @Property(str, constant=True)  # type: ignore[call-overload,untyped-decorator]
    def language(self) -> str:
        return "en"


def offer_to_qml(engine: Any, bridge: Any) -> None:
    """Make `Compare` known to QML in `engine`, as the app's registration does for the other bridges (and
    as it will for this one once it is in the app's list: then that registration is used)."""
    global _singleton_made
    from PySide6.QtQml import QQmlEngine, qmlRegisterSingletonType

    from nanoapp import bridges

    if "Compare" in bridges._NAMES:
        bridges._register_types()
    elif not _singleton_made:
        bridges._factories.append(bridges._factory("Compare"))
        qmlRegisterSingletonType(bridges.URI, 1, 0, "Compare", bridges._factories[-1])
        _singleton_made = True
    key = next(bridges._tokens)
    engine.setProperty(bridges.TOKEN, key)
    bridges._by_engine[key] = {"Compare": bridge, "Language": English()}
    QQmlEngine.setObjectOwnership(bridge, QQmlEngine.ObjectOwnership.CppOwnership)
    engine.destroyed.connect(lambda *_: bridges._by_engine.pop(key, None))


def show_view(
    engine: Any,
    bridge: Any,
    ids: list[str],
    scheme: str = "light",
    width: int = 1000,
    height: int = 800,
) -> Any:
    """A window with `CompareView { runIds: ids }` on `bridge`; a `ShownWindow`, kept by the caller."""
    from PySide6.QtCore import QUrl
    from PySide6.QtQml import QQmlComponent
    from PySide6.QtTest import QTest

    from nanoapp.icons import IconProvider
    from tests.conftest import ShownWindow, require_exposed

    offer_to_qml(engine, bridge)
    engine.addImageProvider("icons", IconProvider())
    warnings: list[str] = []
    engine.warnings.connect(lambda found: warnings.extend(w.toString() for w in found))
    source = _VIEW % {"width": width, "height": height, "scheme": scheme}
    component = QQmlComponent(engine)
    component.setData(source.encode("utf-8"), QUrl("compare.qml"))
    if component.status() != QQmlComponent.Status.Ready:
        raise AssertionError("QML did not load:\n" + component.errorString())
    window = component.create()
    if window is None or component.isError():
        raise AssertionError("QML object not created:\n" + component.errorString())
    window.setProperty("ids", ids)
    window.show()
    require_exposed(QTest.qWaitForWindowExposed(window))
    window.requestActivate()
    QTest.qWaitForWindowActive(window)
    shown = ShownWindow(window, warnings)
    shown._component = component  # kept alive with the window
    return shown


class CompareScreen(Screen):
    """A CompareView open on two runs (or the ones a test gives)."""

    root_name = "compareView"

    def __init__(self, shown: Any, bridge: Compare, folders: list[Path]) -> None:
        super().__init__(shown)
        self.bridge, self.folders = bridge, folders

    def cards(self) -> list[Handle]:
        """The cards, top to bottom (the order of the view's `cards` Repeater)."""
        return self.handle("cards").all()

    def legend(self, card: Handle) -> list[str]:
        """The names in `card`'s legend, top to bottom; none when the legend is not shown."""
        legend = card.part("plotItem.legendView")
        if not legend.shown():
            return []
        return [
            str(row.part("content.label").property("text"))
            for row in legend.part("list").all()
        ]

    def text(self, path: str) -> str:
        return str(self.handle(path).property("text"))
