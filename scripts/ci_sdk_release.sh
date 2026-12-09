#!/usr/bin/env bash
# Moved out of ci.yml unchanged: runs from the repository root.
set -eo pipefail
# a draft, filled and checked, then published; never the latest release. A re-run uploads over it.
tag="$GITHUB_REF_NAME"
flags=(--latest=false)
if [ "$STABLE" != true ]; then flags+=(--prerelease); fi
existing=$(gh release list --limit 200 --json tagName --jq '.[].tagName')
if grep -Fxq "$tag" <<< "$existing"; then
  echo "release $tag exists: uploading over it"
  gh release upload "$tag" dist/* --clobber
else
  gh release create "$tag" --draft --verify-tag --generate-notes "${flags[@]}" dist/*
fi
gh release view "$tag" --json assets --jq '.assets[].name' | sort > assets.txt
for file in dist/*; do
  if ! grep -Fxq "$(basename "$file")" assets.txt; then
    echo "::error::release $tag lacks the asset $(basename "$file"); it stays a draft"
    exit 1
  fi
done
gh release edit "$tag" --draft=false "${flags[@]}"
