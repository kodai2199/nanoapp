"""The languages the app is translated into: one list for the app, the core and the scripts.

The core cannot ask Qt which translations exist, so it learns them here. Adding a language
means adding its code here and an ``app_<code>.ts`` file; a test compares the list with the
translation files in ``src/nanoapp/i18n``.
"""

from __future__ import annotations

__all__ = ["APP_LANGUAGES", "DEFAULT_LANGUAGE"]

DEFAULT_LANGUAGE = "en"  # the language the texts are written in
APP_LANGUAGES = (DEFAULT_LANGUAGE, "it")
