#!/usr/bin/env bash
# Moved out of ci.yml unchanged: runs from the repository root.
set -eo pipefail
# pytest goes into the unzipped app environment, and the screen walk and the every-button test run there.
# The checkout's `src` comes first on the path: these tests look for the repository's plugins beside it,
# which an installed app has not; the Python, Qt and every other package are the zip's own.
if [ "$RUNNER_OS" = Windows ]; then
  py="$RUNNER_TEMP/kept/app-zip/python/python.exe"
  uv pip install --python "$py" --break-system-packages pytest pytest-xdist
else
  py="$RUNNER_TEMP/kept/app-zip/app/bin/python"
  uv pip install --python "$py" pytest pytest-xdist
fi
"$py" -m pytest -p no:cacheprovider -q -n 2 tests/screens/test_guide_walk.py tests/screens/test_every_button.py
