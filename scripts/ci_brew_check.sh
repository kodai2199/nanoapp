#!/usr/bin/env bash
# Moved out of ci.yml unchanged: runs from the repository root.
set -eo pipefail
zip="$PWD/$(ls kind-zips/*.zip)"
uv run --no-project python scripts/package_manifests.py brew --zip "$zip" --url "file://$zip" --out brew-files
cat brew-files/nanoapp.rb
brew tap-new --no-git local/nanoapp
mkdir -p "$(brew --repository local/nanoapp)/Formula"
cp brew-files/nanoapp.rb "$(brew --repository local/nanoapp)/Formula/"
brew install --formula local/nanoapp/nanoapp
nanoapp --version
brew test local/nanoapp/nanoapp
grep -q 'kind = "brew"' "$(brew --prefix nanoapp)/libexec/install.toml"
