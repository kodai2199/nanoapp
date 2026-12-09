#!/usr/bin/env bash
# Moved out of ci.yml unchanged, one group per former step: runs from the repository root.
set -e
echo "::group::The locked versions"
mkdir release-files
uv export --frozen --no-dev --no-emit-workspace --no-hashes -q -o release-files/constraints.txt
echo ::endgroup::
# The wheels and install-requirements.txt are built here by the script the package job runs, with
# the URLs the release will have, so what the install script downloads is what was tested.
echo "::group::The wheels and their requirements"
uv sync --locked
uv run python scripts/build_release.py --out release-files --base-url "https://github.com/kodai2199/nanoapp/releases/download/$GITHUB_REF_NAME"
cp install.ps1 install.sh release-files/
echo ::endgroup::
