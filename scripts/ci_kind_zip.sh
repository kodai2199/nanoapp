#!/usr/bin/env bash
# Moved out of ci.yml unchanged: runs from the repository root.
set -eo pipefail
case "$RUNNER_OS" in
  Linux) kind=aur ;;
  macOS) kind=brew ;;
  Windows) kind=winget ;;
esac
uv run --no-project python scripts/build_installers.py kind-zip --zip "$(ls zips/NanoApp-*.zip)" --kind "$kind" --out kind-zips
ls -l kind-zips
