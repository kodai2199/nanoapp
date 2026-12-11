#!/usr/bin/env bash
# Moved out of ci.yml unchanged, one group per former step: runs from the repository root.
set -eo pipefail
# uv is taken off the script's PATH, so the script installs uv itself (R1).
echo "::group::The script, on a machine with no uv (R1)"
uv run --no-project python scripts/ci_install_check.py install --hide-uv --requirements "$WHEELS_THIS/install-requirements.txt" --constraints "$CONSTRAINTS"
echo ::endgroup::
echo "::group::The installed app runs and passes its self-test"
uv run --no-project python scripts/ci_install_check.py verify
echo ::endgroup::
echo "::group::The same line repairs a broken install (R2)"
uv run --no-project python scripts/ci_install_check.py break
uv run --no-project python scripts/ci_install_check.py install --requirements "$WHEELS_THIS/install-requirements.txt" --constraints "$CONSTRAINTS"
uv run --no-project python scripts/ci_install_check.py verify
echo ::endgroup::
# The base may have no --shortcuts yet, so it is installed without them.
echo "::group::The base commit, installed the same way"
uv run --no-project python scripts/ci_install_check.py install --no-shortcuts --requirements "$WHEELS_BASE/install-requirements.txt" --constraints "$BASE_CONSTRAINTS"
echo ::endgroup::
echo "::group::A real update to the commit, and one made to fail (R9)"
uv run --no-project python scripts/ci_update_check.py --constraints "$CONSTRAINTS" --label "${THIS_COMMIT:0:7}" --requirements "$WHEELS_THIS/install-requirements.txt" --base-requirements "$WHEELS_BASE/install-requirements.txt"
echo ::endgroup::
# The real download path: the script asks a fake release server (over local http) for /latest, follows
# its redirect to the tag, downloads install-requirements.txt, constraints.txt and the wheels, and
# installs from them: the newest release, NANOAPP_VERSION=9.9.9 and v9.9.9 (install.sh on Linux and
# macOS, install.ps1 on Windows, as a file and as `| iex`).
echo "::group::The script downloads a release, resolves its tag, installs its wheels"
uv run pytest tests/packaging/test_install_scripts.py -k release_folder -q -p no:cacheprovider
echo ::endgroup::
