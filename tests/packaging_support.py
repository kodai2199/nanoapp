"""What the packaging tests share: a copy of the repository to build from."""

import shutil
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def copy_repo(work: Path) -> Path:
    copy = work / "repo"
    ignore = shutil.ignore_patterns(
        ".git",
        ".venv",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        "node_modules",
        "dist",
        "site",
    )
    shutil.copytree(REPO, copy, ignore=ignore)
    return copy
