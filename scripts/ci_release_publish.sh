#!/usr/bin/env bash
# Moved out of ci.yml unchanged: runs from the repository root.
set -eo pipefail
# A draft first, so nothing half-uploaded is ever public. A re-run finds the release and uploads again
# over it (--clobber).
tag="$GITHUB_REF_NAME"
if [ "$STABLE" = true ]; then
  create=()
  publish=(--latest)
else
  create=(--prerelease --latest=false)
  publish=(--prerelease --latest=false)
fi
existing=$(gh release list --limit 200 --json tagName --jq '.[].tagName')
if grep -Fxq "$tag" <<< "$existing"; then
  echo "release $tag exists: uploading over it"
  gh release upload "$tag" release-files/* --clobber
else
  gh release create "$tag" --draft --verify-tag --generate-notes "${create[@]}" release-files/*
fi
# GitHub turns spaces in an asset's name into dots.
gh release view "$tag" --json assets --jq '.assets[].name' | sort > assets.txt
missing=0
for file in release-files/*; do
  name=$(basename "$file" | tr ' ' '.')
  if ! grep -Fxq "$name" assets.txt; then
    echo "::error::release $tag lacks the asset $name"
    missing=1
  fi
done
if [ "$missing" != 0 ]; then
  echo "::error::the release stays a draft"
  exit 1
fi
gh release edit "$tag" --draft=false "${publish[@]}"
