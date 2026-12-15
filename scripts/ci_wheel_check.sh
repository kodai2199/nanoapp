#!/usr/bin/env bash
# The wheel holds the guide (the app shows it offline), the plugins, the SDK and the licence, and no
# environment, cache or test. Run after `build_release.py --out release-files`.
set -e
uv run python -m zipfile -l release-files/nanoapp-*.whl > wheel-files.txt
grep -F 'nanoapp/guide/en/index.html' wheel-files.txt
grep -F 'nanoapp/guide/it/use/bench.html' wheel-files.txt
for plugin in fet-analyses gate-drain-map keithley output-curve sim-cryostat sim-lock-in sim-source-meter temperature transfer-curve; do
  grep -F "nanoapp/plugins/$plugin/pyproject.toml" wheel-files.txt
  grep -F "nanoapp/plugins/$plugin/uv.lock" wheel-files.txt
  grep -F "nanoapp/plugins/$plugin/LICENSE" wheel-files.txt
done
# the plugins' lock files take the SDK from ../../packages/nanoapp-sdk, which is here
grep -F 'nanoapp/packages/nanoapp-sdk/pyproject.toml' wheel-files.txt
grep -F 'nanoapp/packages/nanoapp-sdk/LICENSE' wheel-files.txt
grep -F 'nanoapp/packages/nanoapp-sdk/src/nanoapp_sdk/__init__.py' wheel-files.txt
grep -F '.dist-info/licenses/LICENSE' wheel-files.txt
if grep -E 'nanoapp/(plugins|packages)/' wheel-files.txt | grep -E '/(\.venv|__pycache__|\.pytest_cache|tests)/|/test_[^/]*\.py$'; then
  echo "a plugin's environment, cache or test is in the wheel" >&2
  exit 1
fi
