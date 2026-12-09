#!/usr/bin/env bash
# Moved out of ci.yml unchanged: runs from the repository root.
set -eo pipefail
stable=false
if [[ $GITHUB_REF_NAME =~ ^sdk-v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then stable=true; fi
echo "publish=$PUBLISH" >> "$GITHUB_OUTPUT"
echo "stable=$stable" >> "$GITHUB_OUTPUT"
if [ "$PUBLISH" = true ]; then
  if ! [[ $GITHUB_REF_NAME =~ ^sdk-v[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.]+)?$ ]]; then
    echo "::error::tag $GITHUB_REF_NAME is neither sdk-vX.Y.Z nor sdk-vX.Y.Z-suffix"
    exit 1
  fi
  git fetch --no-tags origin +refs/heads/master:refs/remotes/origin/master
  if ! git merge-base --is-ancestor "$GITHUB_SHA" origin/master; then
    echo "::error::the commit of tag $GITHUB_REF_NAME is not on origin/master"
    exit 1
  fi
  version=$(python3 -c "import tomllib; print(tomllib.load(open('packages/nanoapp-sdk/pyproject.toml', 'rb'))['project']['version'])")
  tagged=${GITHUB_REF_NAME#sdk-v}
  if [ "${tagged//-/}" != "${version//-/}" ]; then
    echo "::error::tag $GITHUB_REF_NAME, but the SDK's pyproject.toml says version $version"
    exit 1
  fi
fi
