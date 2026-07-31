from pathlib import Path
from PySide6.QtCore import QObject, QSettings, Property, Slot, Signal, QStandardPaths


class SettingsStore(QObject):
    languageChanged = Signal(str)
    baseDirChanged = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._default_dir = (
            Path(
                QStandardPaths.writableLocation(
                    QStandardPaths.StandardLocation.DocumentsLocation
                )
            )
            / "NanoApp"
        )
        self.settings = QSettings("NanoApp", "general")
        #print(f"Settings are saved at: {self.settings.fileName()}")

    @Property(str, notify=languageChanged)
    def language(self):
        return self.settings.value("language", "en")

    @language.setter
    def language(self, value):
        self.settings.setValue("language", value)
        self.languageChanged.emit(value)

    @Property(str, notify=baseDirChanged)
    def baseDir(self):
        # value = Path(self.settings.value("baseDir"))
        # if not value.is_dir():
        #     value = self._default_dir.mkdir(parents=True, exist_ok=True)
        #     self.settings.setValue("baseDir", str(self._default_dir.resolve()))
        return self.settings.value("baseDir", str(self._default_dir.resolve()))

    @baseDir.setter
    def baseDir(self, value):
        self.settings.setValue("baseDir", str(Path(value).resolve()))
        self.baseDirChanged.emit(value)
