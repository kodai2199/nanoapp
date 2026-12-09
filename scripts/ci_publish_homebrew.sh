#!/usr/bin/env bash
# Moved out of ci.yml unchanged: runs from the repository root.
set -e
if [ "$PUBLISH" != true ]; then echo "::notice::Homebrew tap not updated: dry run"; exit 0; fi
if [ -z "$HOMEBREW_TAP_TOKEN" ]; then echo "::notice::Homebrew tap not updated: no HOMEBREW_TAP_TOKEN secret"; exit 0; fi
git clone "https://x-access-token:${HOMEBREW_TAP_TOKEN}@github.com/kodai2199/homebrew-nanoapp.git" tap
mkdir -p tap/Formula
cp package-files/homebrew/nanoapp.rb tap/Formula/nanoapp.rb
cd tap
git add Formula/nanoapp.rb
if git diff --cached --quiet; then echo "formula unchanged"; exit 0; fi
git -c user.name=github-actions[bot] -c user.email=41898282+github-actions[bot]@users.noreply.github.com commit -m "nanoapp ${GITHUB_REF_NAME#v}"
git push origin HEAD
