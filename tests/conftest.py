"""Shared Qt fixtures for the tests that cross packages (M4 spec).

The environment is set before any Qt import, and PySide6 is imported inside the
fixtures only, so a test that needs no Qt pays nothing. The repository's root
`conftest.py` (fake home) is untouched.
"""

import os
from collections.abc import Callable, Iterator
from typing import Any

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")


@pytest.fixture(scope="session")
def qapp() -> Any:
    """The one QGuiApplication of the test process (an existing one is reused)."""
    from PySide6.QtGui import QGuiApplication

    app = QGuiApplication.instance() or QGuiApplication(["nanoapp-tests"])
    yield app


@pytest.fixture
def qml_engine(qapp: Any) -> Iterator[Any]:
    """A QQmlEngine that finds the app's QML modules, deleted after the test."""
    import shiboken6
    from PySide6.QtQml import QQmlEngine

    from nanoapp.app import QML_DIR

    engine = QQmlEngine()
    engine.addImportPath(str(QML_DIR))
    yield engine
    shiboken6.delete(engine)


@pytest.fixture
def process_events(qapp: Any) -> Callable[[], None]:
    """Let bindings and queued signals settle."""

    def run() -> None:
        qapp.processEvents()
        qapp.processEvents()

    return run


@pytest.fixture
def load_qml(qml_engine: Any) -> Iterator[Callable[..., Any]]:
    """Create an object from QML text; fail the test with the QML errors if it does not load."""
    from PySide6.QtCore import QEvent, QUrl
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlComponent

    made: list[tuple[Any, Any]] = []

    def load(source: str, **initial: Any) -> Any:
        component = QQmlComponent(qml_engine)
        component.setData(source.encode("utf-8"), QUrl("inline.qml"))
        if component.status() != QQmlComponent.Status.Ready:
            pytest.fail("QML did not load:\n" + component.errorString())
        obj = component.createWithInitialProperties(initial)
        if obj is None or component.isError():
            pytest.fail("QML object not created:\n" + component.errorString())
        made.append((component, obj))
        return obj

    yield load
    for _component, obj in reversed(made):
        obj.deleteLater()
    QGuiApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    made.clear()
