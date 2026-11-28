"""Window for the plugin-ipc spike. Run: uv run python spikes/plugin-ipc/app/main.py [--no-isolation]"""

import os
import sys
from pathlib import Path

SPIKE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SPIKE / "host"))

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine  # noqa: E402
from PySide6.QtQuick import QQuickWindow  # noqa: E402, F401  (so the root object is a QQuickWindow)

from backend import Backend  # noqa: E402
from nanoapp_host.session import Session  # noqa: E402


def main() -> int:
    session = Session(
        SPIKE / "bench.toml",
        SPIKE / "plugins" / "transfer-curve",
        isolated="--no-isolation" not in sys.argv,
    )
    app = QGuiApplication(sys.argv)
    app.setApplicationName("plugin-ipc spike")
    backend = Backend(session)
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("backend", backend)
    engine.load(Path(__file__).resolve().parent / "qml" / "Main.qml")
    if not engine.rootObjects():
        return 1
    backend.open()
    app.aboutToQuit.connect(backend.close)
    if grab_dir := os.environ.get("SPIKE_GRAB"):
        _self_check(engine, backend, Path(grab_dir))
    return app.exec()


def _self_check(engine: QQmlApplicationEngine, backend: Backend, out: Path) -> None:
    """Spike only: start one run and save two pictures of our own window."""
    window = engine.rootObjects()[0]
    out.mkdir(parents=True, exist_ok=True)

    def grab(name: str) -> None:
        window.grabWindow().save(str(out / name))

    QTimer.singleShot(1500, lambda: backend.start({"step": 0.25, "settle": 0.02}))
    QTimer.singleShot(3500, lambda: grab("running.png"))
    QTimer.singleShot(9000, lambda: grab("finished.png"))


if __name__ == "__main__":
    sys.exit(main())
