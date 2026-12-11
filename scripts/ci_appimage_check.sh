#!/usr/bin/env bash
# Moved out of ci.yml unchanged: runs from the repository root.
set -eo pipefail
# The AppImage (specs/tech_stack.html, "AppImage"): the Linux zip in an AppDir, packed by appimagetool with the static
# type-2 runtime, both pinned and checked by sha256 in the script. Then its --version through the runtime,
# and the self-test (plugin workers on the simulated source meter) from two read-only mounts at once,
# each at its own path; where FUSE cannot mount, from two extracted copies made read-only.
sudo apt-get update && sudo apt-get install -y fuse3 libegl1 libgl1 libxkbcommon0 libfontconfig1 libdbus-1-3
uv run --no-project python scripts/build_installers.py appimage --zip "$(ls zips/NanoApp-*-linux-*.zip)" --out appimage
ls -l appimage/*.AppImage
uv sync --locked
NANOAPP_APPIMAGE_FILE="$(ls "$PWD"/appimage/NanoApp-*-x86_64.AppImage)" uv run pytest tests/packaging/test_appimage.py -q -p no:cacheprovider
