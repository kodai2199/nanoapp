"""The workspace installs the app's two libraries (M0 spec, F1 and F2)."""

import importlib
import re
from importlib.metadata import version

import pytest

PACKAGES = {"nanoapp_core": "nanoapp-core", "nanoapp_sdk": "nanoapp-sdk"}


@pytest.mark.parametrize("module_name", PACKAGES)
def test_package_imports_and_reports_its_version(module_name: str) -> None:
    module = importlib.import_module(module_name)
    assert re.fullmatch(r"\d+\.\d+\.\d+", module.__version__)


@pytest.mark.parametrize("module_name", PACKAGES)
def test_version_matches_the_installed_distribution(module_name: str) -> None:
    module = importlib.import_module(module_name)
    assert module.__version__ == version(PACKAGES[module_name])
