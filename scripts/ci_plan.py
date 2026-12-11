"""What a CI run needs, decided from the event and the files a pull request changes.

python scripts/ci_plan.py        (in the `changes` job: reads the environment, writes $GITHUB_OUTPUT)

Outputs, each a string the workflow compares:
  code       "true" unless a pull request changes only specs/ or Markdown outside the guide.
  full       "true" when Windows and macOS must run too (see `touches_per_system`).
  packaging  "true" when the packaging jobs must run (see `touches_packaging`); implies code.
  systems    JSON list of runners the matrix jobs use: all three when `full`, else Linux alone.
Everything but a pull request (push to master, tag, nightly, manual run) needs it all.
Standard library only.
"""

import fnmatch
import json
import os
import subprocess
import sys
from pathlib import Path

ALL_SYSTEMS = ["ubuntu-latest", "windows-latest", "macos-latest"]
FULL_LABEL = "full-ci"

# What differs per system: the code that talks to the desktop, the packaging, the CI itself.
PER_SYSTEM = [
    "src/nanoapp/shortcuts.py",
    "src/nanoapp/identity.py",
    "src/nanoapp/app.py",
    "packaging/*",
    "scripts/build_*",
    "scripts/ci_*",
    ".github/*",
]
# Changing any of these can change what is built, installed or shipped.
PACKAGING = [
    "packaging/*",
    "scripts/*",
    ".github/*",
    "install.sh",
    "install.ps1",
    "pyproject.toml",
    "*/pyproject.toml",
    "uv.lock",
    "*/uv.lock",
]
# Not shipped, so adding or removing one of these changes nothing in a wheel or a zip.
NOT_SHIPPED = ["specs/*", "tests/*", "*/tests/*", "tools/*", "*.md"]


def matches(path: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns)


def touches_code(paths: list[str]) -> bool:
    """The guide is built and tested, so it counts as code; specs and other Markdown do not."""
    return any(
        path.startswith("guide/") or not matches(path, ["specs/*", "*.md"])
        for path in paths
    )


def touches_per_system(paths: list[str], labels: list[str]) -> bool:
    return FULL_LABEL in labels or any(matches(path, PER_SYSTEM) for path in paths)


def touches_packaging(changes: list[tuple[str, str]]) -> bool:
    """`changes` are (status letter, path). Packaging could have changed when a packaging file
    changed, or a shipped file was added, deleted or renamed (so the wheel's contents differ).
    Editing an existing source file does not count: the nightly and master runs cover it."""
    for status, path in changes:
        if matches(path, PACKAGING):
            return True
        if status != "M" and not matches(path, NOT_SHIPPED):
            return True
    return False


def plan(
    event: str, changes: list[tuple[str, str]], labels: list[str]
) -> dict[str, str]:
    if event != "pull_request":
        code = full = packaging = True
    else:
        paths = [path for _, path in changes]
        code = touches_code(paths)
        full = touches_per_system(paths, labels)
        packaging = code and touches_packaging(changes)
    return {
        "code": str(code).lower(),
        "full": str(full).lower(),
        "packaging": str(packaging).lower(),
        "systems": json.dumps(ALL_SYSTEMS if full else ALL_SYSTEMS[:1]),
    }


def parse_name_status(text: str) -> list[tuple[str, str]]:
    """`git diff --name-status` lines: "M\\tpath", "R100\\told\\tnew" (both paths of a rename count)."""
    changes: list[tuple[str, str]] = []
    for line in text.splitlines():
        status, *paths = line.split("\t")
        changes.extend((status[:1], path) for path in paths)
    return changes


def pull_request_labels() -> list[str]:
    """The labels now (a re-run sees a label added since), else those the event carried."""
    number = os.environ.get("PR_NUMBER")
    if number and os.environ.get("GH_TOKEN"):
        done = subprocess.run(
            ["gh", "pr", "view", number, "--json", "labels", "--jq", ".labels[].name"],
            capture_output=True,
            text=True,
        )
        if done.returncode == 0:
            return done.stdout.split()
    payload = Path(os.environ.get("GITHUB_EVENT_PATH", ""))
    if payload.is_file():
        event = json.loads(payload.read_text(encoding="utf-8"))
        return [
            label["name"] for label in event.get("pull_request", {}).get("labels", [])
        ]
    return []


def main() -> int:
    event = os.environ.get("GITHUB_EVENT_NAME", "")
    changes: list[tuple[str, str]] = []
    labels: list[str] = []
    if event == "pull_request":
        # The checkout is the merge commit: its first parent is the base, the diff the pull request's own.
        diff = subprocess.run(
            ["git", "diff", "--name-status", "HEAD^1", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        )
        print(diff.stdout)
        changes = parse_name_status(diff.stdout)
        labels = pull_request_labels()
        print("labels:", labels)
    outputs = plan(event, changes, labels)
    lines = [f"{key}={value}" for key, value in outputs.items()]
    print("\n".join(lines))
    target = os.environ.get("GITHUB_OUTPUT")
    if target:
        with open(target, "a", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
