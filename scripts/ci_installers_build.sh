#!/usr/bin/env bash
# Moved out of ci.yml unchanged, one group per former step: runs from the repository root.
set -eo pipefail
echo "::group::Folders of this run"
{
  echo "UV_TOOL_DIR=$RUNNER_TEMP/uv-tools"
  echo "UV_TOOL_BIN_DIR=$RUNNER_TEMP/uv-bin"
  echo "WHEELS=$RUNNER_TEMP/wheels"
  echo "CONSTRAINTS=$RUNNER_TEMP/constraints.txt"
} >> "$GITHUB_ENV"
echo ::endgroup::
# the variables just written to $GITHUB_ENV are for the later steps; this script needs them now
WHEELS="$RUNNER_TEMP/wheels"
CONSTRAINTS="$RUNNER_TEMP/constraints.txt"
echo "::group::Wheels and constraints of this commit"
uv sync --locked
uv run python scripts/build_release.py --out "$WHEELS"
uv export --frozen --no-dev --no-emit-workspace --no-hashes -q -o "$CONSTRAINTS"
echo ::endgroup::
echo "::group::Make the installers"
if [ "$RUNNER_OS" = Windows ]; then
  uv run python scripts/build_installers.py windows --out installers
else
  uv run python scripts/build_installers.py scripts --out installers
fi
ls -l installers
echo ::endgroup::
