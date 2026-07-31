from pathlib import Path
from PySide6.QtCore import QObject, Slot, Signal, QLocale, Property, QTranslator, QCoreApplication
from PySide6.QtQml import QQmlApplicationEngine
from src.nanoapp.settings_store import SettingsStore

class LanguageController(QObject):
    availableLanguagesChanged = Signal()

    def __init__(self, settings: SettingsStore, engine: QQmlApplicationEngine, i18n_dir: Path):
        super().__init__()
        self._settings = settings
        self._engine = engine
        self.i18n_dir = i18n_dir
        self._languages = self._scan_languages()
        self.translator = QTranslator()
        settings.languageChanged.connect(self.setLanguage)

    def _scan_languages(self) -> list:
        """Scans the i18n directory for .qm files and resolves their respective language names"""
        languages = []
        for qm_file in self.i18n_dir.glob("app_*.qm"):
            lang_code = qm_file.stem.split("_")[-1]
            name = QLocale.codeToLanguage(lang_code).name
            languages.append({"code": lang_code, "name": name.capitalize() if name else lang_code.upper()})
        #print(languages)
        return languages

    @Property('QVariantList', notify=availableLanguagesChanged)
    def availableLanguages(self):
        """Exposes the discovered languages as a model for QML"""
        return self._languages

    @Slot(str)
    def setLanguage(self, language_code):
        qm_path = str(self.i18n_dir / f"app_{language_code}.qm")
        
        # Remove old translator to ensure priority and trigger events
        QCoreApplication.instance().removeTranslator(self.translator)
        
        if self.translator.load(qm_path):
            QCoreApplication.instance().installTranslator(self.translator)
            
            # The modern Qt 6 command to instantly refresh all UI text
            self._engine.retranslate()


