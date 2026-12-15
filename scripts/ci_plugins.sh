#!/usr/bin/env bash
# Each plugin in its own environment, from its own lock file, with nothing of the app installed:
# the way its author tests it. The manifest must match the code. usage: ci_plugins.sh PYTHON
set -eo pipefail
py="$1"
for plugin in keithley transfer-curve sim-source-meter sim-lock-in sim-cryostat temperature output-curve fet-analyses gate-drain-map; do
  echo "::group::$plugin"
  cd "plugins/$plugin"
  uv sync --locked --python "$py"
  uv run --locked --python "$py" python -m nanoapp_sdk check
  uv run --locked --python "$py" pytest
  cd ../..
  echo "::endgroup::"
done
