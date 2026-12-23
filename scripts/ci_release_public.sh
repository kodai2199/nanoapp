#!/usr/bin/env bash
# A re-run of a published tag builds the files again, and they differ (a zip keeps its files' times),
# while the public ones are never replaced. So they are put over the built ones before anything reads
# them: the package managers must be given the hashes of what they will download.
set -eo pipefail
[ "$PUBLISH" = true ] || exit 0
tag="$GITHUB_REF_NAME"
state=$(bash "$(dirname "$0")/ci_release_state.sh" "$tag")
[ "$state" = public ] || exit 0
# a release made by hand may have no file yet, which gh download calls an error
assets=$(gh release view "$tag" --json assets --jq '.assets[].name')
[ -n "$assets" ] || exit 0
gh release download "$tag" -D release-files --clobber
