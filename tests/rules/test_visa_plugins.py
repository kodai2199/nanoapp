"""Every first-party plugin that needs PyVISA is left out of the offline plugin builds (M9.1 P9)."""

from pathlib import Path

from core_support.live import VISA_PLUGINS

REPO = Path(__file__).resolve().parents[2]


def test_every_plugin_depending_on_pyvisa_is_in_the_set() -> None:
    needing = {
        folder.name
        for folder in (REPO / "plugins").iterdir()
        if '"pyvisa"' in (folder / "pyproject.toml").read_text(encoding="utf-8")
    }
    assert needing == VISA_PLUGINS
