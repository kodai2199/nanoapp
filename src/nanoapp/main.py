import os
import sys
import signal
from pathlib import Path
from PySide6.QtWidgets import QApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtCore import QCoreApplication, QTimer
from PySide6.QtQuickControls2 import QQuickStyle

from src.nanoapp.settings_store import SettingsStore
from src.nanoapp.user_directory_manager import UserDirectoryManager
from src.nanoapp.experiments_directory_manager import ExperimentsDirectoryManager
from src.nanoapp.language_controller import LanguageController


def handle_sigint(signum, frame):
    """
    Called when Ctrl+C is pressed.
    Triggers a clean shutdown of the Qt event loop.
    """
    print("\n[NanoApp] Ctrl+C received. Shutting down cleanly...")
    QCoreApplication.quit()


def main():
    if sys.platform.startswith("linux"):
        # Required to get native file dialogs.
        os.environ["QT_QPA_PLATFORMTHEME"] = "xdgdesktopportal"

    base_dir = Path(__file__).parent
    qml_file = base_dir / "ui" / "main.qml"
    settings_store = SettingsStore()
    user_dir_manager = UserDirectoryManager(settings_store)
    experiments_directory_manager = ExperimentsDirectoryManager(settings_store, user_dir_manager)

    app = QApplication(sys.argv)

    QQuickStyle.setStyle("Basic")

    signal.signal(signal.SIGINT, handle_sigint)
    timer = QTimer()
    timer.start(200)
    timer.timeout.connect(lambda: None)

    engine = QQmlApplicationEngine()
    language_controller = LanguageController(settings_store, engine, base_dir / "i18n")

    engine.quit.connect(app.quit)
    engine.addImportPath(os.path.dirname(str(Path(os.path.abspath(__file__)) / "ui")))
    engine.rootContext().setContextProperty("userDirectoryManager", user_dir_manager)
    engine.rootContext().setContextProperty("experimentsDirectoryManager", experiments_directory_manager)
    engine.rootContext().setContextProperty("experimentsFolderManager", experiments_directory_manager)
    engine.rootContext().setContextProperty("experimentGroupManager", experiments_directory_manager)
    engine.rootContext().setContextProperty("settingsStore", settings_store)
    engine.rootContext().setContextProperty("languageController", language_controller)
    engine.load(qml_file)

    language_controller.setLanguage(settings_store.language)

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
