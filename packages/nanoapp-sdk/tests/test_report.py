"""``sync --report``, which the app reads a plugin with: a real process whose standard input the
app holds open (M10 R11, R22)."""

import json
import subprocess
import sys

from nanoapp_sdk.wire import PROTOCOL

PROJECT = """[project]
name = "plug"
version = "0.1.0"

[tool.nanoapp]
entries = ["exp:demo"]
"""

NOISY = """import os
import sys
import threading

from nanoapp_sdk import experiment

print("printed")
os.write(1, b"written\\n")
assert sys.stdin.read() == ""
threading.Thread(target=threading.Event().wait).start()


@experiment(name="Demo", columns={"x": "V"})
def demo(run):
    run.emit(x=1.0)
"""


def report(folder, code: str) -> tuple[list[dict], str]:
    (folder / "pyproject.toml").write_text(PROJECT, encoding="utf-8")
    (folder / "exp.py").write_text(code, encoding="utf-8")
    process = subprocess.Popen(
        [sys.executable, "-m", "nanoapp_sdk", "sync", "--report"],
        cwd=folder,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        assert process.wait(30) == 0  # its input stays open
    finally:
        process.kill()
    with process.stdout, process.stderr, process.stdin:
        said = [json.loads(line) for line in process.stdout]
        return said, process.stderr.read().decode()


def test_the_report_is_apart_from_what_the_plugin_does(tmp_path):
    said, noise = report(tmp_path, NOISY)
    assert said == [{"protocol": PROTOCOL}, {"loading": "exp"}, {"done": True}]
    assert "printed" in noise and "written" in noise


def test_a_declaration_names_its_place_once(tmp_path):
    code = NOISY[: NOISY.index("print(")].replace("import os\n", "") + (
        '@experiment(name="Demo", columns={})\ndef demo(run):\n    pass\n'
    )
    said = report(tmp_path, code)[0][-1]["mistake"]
    assert said.startswith("exp.py:") and said.count("exp.py") == 1, said


def test_a_declaration_under_src_keeps_its_folder(tmp_path):
    (tmp_path / "src" / "lib").mkdir(parents=True)
    code = NOISY[: NOISY.index("print(")].replace("import os\n", "") + (
        '@experiment(name="Demo", columns={})\ndef demo(run):\n    pass\n'
    )
    (tmp_path / "src" / "lib" / "__init__.py").write_text("")
    (tmp_path / "src" / "lib" / "deep.py").write_text(code, encoding="utf-8")
    said = report(tmp_path, "import sys\nsys.path.append('src')\nimport lib.deep\n")[0][
        -1
    ]["mistake"]
    assert said.startswith("src/lib/deep.py:") and said.count("deep.py") == 1, said
