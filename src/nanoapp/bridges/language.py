"""The language bridge: the translator, the languages found and the language per user."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from nanoapp_core.datafolder import SettingsDamaged
from PySide6.QtCore import (
    Property,
    QCoreApplication,
    QObject,
    QTranslator,
    Signal,
)

from nanoapp.bridges.base import Bridge, action, refuse
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.shell import Shell

# Each language in its own name; a code that is not here shows as the code.
NATIVE_NAMES = {
    "en": "English",
    "it": "Italiano",
    "de": "Deutsch",
    "fr": "Français",
    "es": "Español",
    "pt": "Português",
    "nl": "Nederlands",
    "pl": "Polski",
    "ru": "Русский",
    "ja": "日本語",
    "zh": "中文",
}
_CODE = re.compile(r"[A-Za-z_-]{2,8}")


def _scan(i18n_dir: Path) -> list[dict[str, str]]:
    """English, then every language with an ``app_<code>.qm`` in ``i18n_dir``, by code."""
    codes = {"en"}
    try:
        for entry in i18n_dir.glob("app_*.qm"):
            code = entry.stem[len("app_") :]
            if _CODE.fullmatch(code):
                codes.add(code)
    except OSError:
        pass
    ordered = ["en", *sorted(codes - {"en"})]
    return [{"code": code, "name": NATIVE_NAMES.get(code, code)} for code in ordered]


class Language(Bridge):
    """The interface language. ``engine`` is set by the app and may stay None."""

    languageChanged = Signal()
    languagesChanged = Signal()
    pairChanged = Signal()

    def __init__(
        self,
        context: AppContext,
        shell: Shell,
        i18n_dir: Path,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(context, parent)
        self._shell = shell
        self._i18n_dir = Path(i18n_dir)
        self.engine: Any = None
        self._languages = _scan(self._i18n_dir)
        self._language = "en"
        self._translator: QTranslator | None = None
        self._pair: list[dict[str, str]] = []
        self._apply(context.settings.language or "en")
        shell.userChosen.connect(self._on_user_chosen)

    def _get_language(self) -> str:
        return self._language

    def _get_languages(self) -> list:
        return self._languages

    def _get_pair(self) -> list:
        return self._pair

    language = Property(str, _get_language, notify=languageChanged)
    languages = Property("QVariantList", _get_languages, notify=languagesChanged)
    # English and one other language, for the side bar's switch (the language in use if not English,
    # else the one last chosen, Italian by default); English alone when no other is installed.
    pair = Property("QVariantList", _get_pair, notify=pairChanged)

    def _entry(self, code: str) -> dict[str, str]:
        return next(entry for entry in self._languages if entry["code"] == code)

    def _compute_pair(self) -> list[dict[str, str]]:
        others = [e["code"] for e in self._languages if e["code"] != "en"]
        if self._language != "en":
            other = self._language
        else:
            user = self._shell.current_user()
            remembered = [
                code
                for code in (
                    user.settings.other_language if user is not None else None,
                    self._context.settings.other_language,
                )
                if code in others
            ]
            if remembered:
                other = remembered[0]
            elif "it" in others:
                other = "it"
            elif others:
                other = others[0]
            else:
                return [self._entry("en")]
        return [self._entry("en"), self._entry(other)]

    def _refresh_pair(self) -> None:
        pair = self._compute_pair()
        if pair != self._pair:
            self._pair = pair
            self.pairChanged.emit()

    def _available(self, code: str) -> bool:
        return any(entry["code"] == code for entry in self._languages)

    def _apply(self, code: str) -> None:
        """Install the translator of ``code`` (none for English without a file)."""
        if not self._available(code):
            code = "en"
        if self._translator is not None:
            QCoreApplication.removeTranslator(self._translator)
            self._translator.deleteLater()
            self._translator = None
        translator = QTranslator(self)
        if translator.load(str(self._i18n_dir / f"app_{code}.qm")):
            QCoreApplication.installTranslator(translator)
            self._translator = translator
        else:
            translator.deleteLater()
        if self.engine is not None:
            self.engine.retranslate()
        if code != self._language:
            self._language = code
            self._context.language = code
            self.languageChanged.emit()
        self._refresh_pair()

    def close(self) -> None:
        """Remove the translator this bridge installed; safe to call again."""
        if self._translator is not None:
            QCoreApplication.removeTranslator(self._translator)
            self._translator.deleteLater()
            self._translator = None

    def _on_user_chosen(self, _folder: str) -> None:
        user = self._shell.current_user()
        self._apply(user.settings.language if user is not None else "en")

    @action("setLanguage", str, result=bool, nothing=False)
    def setLanguage(self, code: str) -> bool:
        """Use ``code``; kept in the settings and in the chosen user's settings."""
        if not self._available(code):
            refuse("invalid", code)
        # The switch keeps the last language other than English: the one chosen, or the one left for English.
        remember = code if code != "en" else self._language
        changes: dict[str, str] = {"language": code}
        if remember != "en":
            changes["other_language"] = remember
        try:
            self._shell.update_settings(**changes)
        except SettingsDamaged as error:  # the language still holds for the session
            self.refused.emit("setLanguage", "damaged-user-settings", str(error.path))
        self._apply(code)
        self._context.settings.language = code
        if remember != "en":
            self._context.settings.other_language = remember
        self._context.save()
        self._refresh_pair()
        return True
