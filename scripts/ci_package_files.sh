#!/usr/bin/env bash
# Moved out of ci.yml unchanged: runs from the repository root.
set -e
# Version, URL and sha256 go into each package manager's files (D13, D14, D16); the files wait here
# for the steps below and for the winget job.
for item in "brew homebrew macos" "aur aur linux" "winget winget windows"; do
  set -- $item
  zips=(release-files/NanoApp-*-"$3"-*-"$1".zip)
  [ ${#zips[@]} -eq 1 ] && [ -f "${zips[0]}" ] || { echo "want one $1 zip, found: ${zips[*]}" >&2; exit 1; }
  uv run --no-project python scripts/package_manifests.py "$1" --zip "${zips[0]}" --out "package-files/$2"
done
find package-files -type f | sort
