#!/usr/bin/env bash
# Moved out of ci.yml unchanged, one group per former step: runs from the repository root.
set -eo pipefail
# The release job attaches this file: the locked versions, without the repository's own packages.
echo "::group::Constraints of the commit and of the base"
uv export --frozen --no-dev --no-emit-workspace --no-hashes -q -o "$CONSTRAINTS"
git worktree add --detach "$RUNNER_TEMP/base" "$BASE_COMMIT"
uv export --frozen --no-dev --no-emit-workspace --no-hashes -q --project "$RUNNER_TEMP/base" -o "$BASE_CONSTRAINTS"
echo ::endgroup::
# What a release installs: this commit's wheels with the plugins and the guide staged in, built by
# the script the release job runs; the files are named by file:// URLs of their folder.
echo "::group::Build the wheels of the commit"
uv sync --locked
uv run python scripts/build_release.py --out "$WHEELS_THIS"
echo ::endgroup::
# The base is built like this commit: the update check needs a working base.
echo "::group::Build the wheels of the base"
uv run python scripts/build_release.py --root "$RUNNER_TEMP/base" --out "$WHEELS_BASE"
echo ::endgroup::
