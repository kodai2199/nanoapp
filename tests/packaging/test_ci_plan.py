"""scripts/ci_plan.py (what a CI run needs) and scripts/ci_issue.py (the failed-run issue)."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent.parent


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


ci_plan = load("ci_plan")
ci_issue = load("ci_issue")
ALL = ["ubuntu-latest", "windows-latest", "macos-latest"]


def pr(
    *paths: str, labels: list[str] | None = None, status: str = "M"
) -> dict[str, str]:
    return ci_plan.plan(
        "pull_request", [(status, path) for path in paths], labels or []
    )


@pytest.mark.parametrize("event", ["push", "schedule", "workflow_dispatch"])
def test_everything_but_a_pull_request_runs_everything(event: str) -> None:
    out = ci_plan.plan(event, [], [])
    assert (out["code"], out["full"], out["packaging"]) == ("true", "true", "true")
    assert json.loads(out["systems"]) == ALL


def test_specs_and_markdown_run_no_tests() -> None:
    out = pr("specs/m9.html", "README.md", "docs/notes.md")
    assert (out["code"], out["packaging"]) == ("false", "false")


def test_guide_markdown_is_code() -> None:
    assert pr("guide/en/index.md")["code"] == "true"


def test_plain_source_change_is_linux_only_without_packaging() -> None:
    out = pr(
        "packages/nanoapp-core/src/nanoapp_core/bench.py", "src/nanoapp/qml/Main.qml"
    )
    assert (out["code"], out["full"], out["packaging"]) == ("true", "false", "false")
    assert json.loads(out["systems"]) == ["ubuntu-latest"]


@pytest.mark.parametrize(
    "path",
    [
        "src/nanoapp/shortcuts.py",
        "src/nanoapp/identity.py",
        "src/nanoapp/app.py",
        "packaging/windows/NanoApp.iss",
        "scripts/build_zip.py",
        "scripts/ci_install_check.py",
        ".github/workflows/ci.yml",
        ".github/actions/setup/action.yml",
    ],
)
def test_per_system_code_runs_every_system(path: str) -> None:
    out = pr(path)
    assert out["full"] == "true"
    assert json.loads(out["systems"]) == ALL


def test_the_label_runs_every_system() -> None:
    assert pr("src/nanoapp/qml/Main.qml", labels=["full-ci"])["full"] == "true"
    assert pr("src/nanoapp/qml/Main.qml", labels=["other"])["full"] == "false"


@pytest.mark.parametrize(
    "path",
    [
        "pyproject.toml",
        "plugins/output-curve/uv.lock",
        "uv.lock",
        "scripts/guide.py",
        "install.sh",
    ],
)
def test_packaging_files_run_the_packaging_jobs(path: str) -> None:
    assert pr(path)["packaging"] == "true"


def test_a_new_or_removed_shipped_file_runs_the_packaging_jobs() -> None:
    assert pr("src/nanoapp/newmodule.py", status="A")["packaging"] == "true"
    assert pr("plugins/output-curve/src/old.py", status="D")["packaging"] == "true"
    assert (
        pr("tests/test_new.py", "packages/nanoapp-sdk/tests/test_new.py", status="A")[
            "packaging"
        ]
        == "false"
    )


def test_parse_name_status_keeps_both_sides_of_a_rename() -> None:
    text = "M\tsrc/a.py\nR100\told/b.py\tnew/b.py\nA\tc.py\n"
    assert ci_plan.parse_name_status(text) == [
        ("M", "src/a.py"),
        ("R", "old/b.py"),
        ("R", "new/b.py"),
        ("A", "c.py"),
    ]


def test_only_failed_jobs_get_an_issue() -> None:
    needs = {
        "lint": {"result": "success"},
        "install": {"result": "failure"},
        "zip": {"result": "skipped"},
        "tests": {"result": "failure"},
        "sdk": {"result": "cancelled"},
    }
    assert ci_issue.failed_jobs(needs) == ["install", "tests"]
