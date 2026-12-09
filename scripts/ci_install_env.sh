#!/usr/bin/env bash
# Moved out of ci.yml unchanged: runs from the repository root.
set -eo pipefail
# The build runs from the checkout, its wheels go in folders of their own names (the update
# check tells the two builds apart by the folder), the tool folders are fresh ones under the
# runner's temp folder, and the base is a worktree beside them.
this=$(git rev-parse HEAD)
base=${PR_BASE_SHA:-$(git rev-parse HEAD~1)}
{
  echo "UV_TOOL_DIR=$RUNNER_TEMP/uv-tools"
  echo "UV_TOOL_BIN_DIR=$RUNNER_TEMP/uv-bin"
  echo "CONSTRAINTS=$RUNNER_TEMP/constraints.txt"
  echo "BASE_CONSTRAINTS=$RUNNER_TEMP/base-constraints.txt"
  echo "WHEELS_THIS=$RUNNER_TEMP/wheels-this"
  echo "WHEELS_BASE=$RUNNER_TEMP/wheels-base"
  echo "BASE_COMMIT=$base"
  echo "THIS_COMMIT=$this"
} >> "$GITHUB_ENV"
