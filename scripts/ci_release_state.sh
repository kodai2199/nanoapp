#!/usr/bin/env bash
# What the release of the tag $1 is: "new", "draft" or "public". Fails when gh does not say, so
# that nothing is uploaded over a release that may be public.
set -eo pipefail
existing=$(gh release list --limit 200 --json tagName --jq '.[].tagName')
if ! grep -Fxq "$1" <<< "$existing"; then
  echo new
  exit 0
fi
draft=$(gh release view "$1" --json isDraft --jq .isDraft)
case "$draft" in
  true) echo draft ;;
  false) echo public ;;
  *) exit 1 ;;
esac
