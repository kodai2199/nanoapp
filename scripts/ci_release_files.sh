#!/usr/bin/env bash
# Moved out of ci.yml unchanged: runs from the repository root.
set -eo pipefail
# What the installers and the package managers fetch must all be there, dry run or not.
for want in install-requirements.txt constraints.txt install.sh install.ps1 \
  'nanoapp-*.whl' 'nanoapp_core-*.whl' 'nanoapp_sdk-*.whl' \
  NanoApp-Setup.exe Install-NanoApp-macos.zip install-nanoapp.sh \
  'NanoApp-*-linux-*.zip' 'NanoApp-*-macos-*.zip' 'NanoApp-*-windows-*.zip' \
  'NanoApp-*-x86_64.AppImage'; do
  # shellcheck disable=SC2086
  if ! ls release-files/$want > /dev/null 2>&1; then
    echo "::error::release-files has no $want"
    exit 1
  fi
done
ls -l release-files
