#!/usr/bin/env bash
# Moved out of ci.yml unchanged: runs from the repository root.
set -eo pipefail
work="$RUNNER_TEMP/aur"
mkdir -p "$work/pkg"
cp kind-zips/*.zip "$work/"
name=$(basename "$work"/*.zip)
uv run --no-project python scripts/package_manifests.py aur --zip "$work/$name" --url "file:///work/$name" --out "$work/pkg"
cat "$work/pkg/PKGBUILD"
# makepkg refuses root and needs no runtime library to build; pacman -U below installs the package
# WITH its depends (no --nodeps there), so a library the package forgot to name fails the check.
docker run --rm -v "$work":/work -e QT_QPA_PLATFORM=offscreen archlinux:latest bash -euxc '
  pacman -Syu --noconfirm --needed base-devel
  useradd -m builder
  chown -R builder /work
  su builder -c "cd /work/pkg && makepkg --nodeps --noconfirm --nocolor --force"
  pacman -U --noconfirm /work/pkg/nanoapp-bin-*.pkg.tar.zst
  nanoapp --version
  nanoapp --self-test
  readlink /usr/bin/nanoapp
  test -f /usr/share/applications/nanoapp.desktop
  test -f /usr/share/icons/hicolor/scalable/apps/nanoapp.svg
  test -f /usr/share/licenses/nanoapp-bin/LICENSE
  grep -q "kind = \"aur\"" /opt/nanoapp/install.toml
'
