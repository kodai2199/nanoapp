"""The plugins `core_support.analyses` makes are found wherever the tests run."""

import subprocess
import sys
import textwrap
from pathlib import Path

HERE = Path(__file__).resolve().parent

SCRIPT = """
import importlib.util, sys
from pathlib import Path
spec = importlib.util.spec_from_file_location("support", sys.argv[1])
support = importlib.util.module_from_spec(spec)
spec.loader.exec_module(support)
block = support.analysis_block("p:a", {"en": "Mobility", "it": "Mobilit\\u00e0"}, {"vg": "V"})
plugin = support.plugin_of(Path(sys.argv[2]), "p", [block])
print(plugin.name)
"""


def test_a_plugin_with_a_name_in_a_language_is_found_under_any_locale(tmp_path):
    """Windows writes a file in its ANSI code page unless told UTF-8, and the
    reader of the manifest then finds no plugin: the same on a C locale."""
    env = {
        "PATH": "",
        "LC_ALL": "C",
        "PYTHONCOERCECLOCALE": "0",
        "PYTHONUTF8": "0",
    }
    done = subprocess.run(
        [
            sys.executable,
            "-c",
            textwrap.dedent(SCRIPT),
            str(HERE / "core_support" / "analyses.py"),
            str(tmp_path),
        ],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "p"
