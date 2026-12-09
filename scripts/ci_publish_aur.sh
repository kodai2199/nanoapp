#!/usr/bin/env bash
# Moved out of ci.yml unchanged: runs from the repository root.
set -e
if [ "$PUBLISH" != true ]; then echo "::notice::AUR not updated: dry run"; exit 0; fi
if [ -z "$AUR_SSH_KEY" ]; then echo "::notice::AUR not updated: no AUR_SSH_KEY secret"; exit 0; fi
install -d -m 700 ~/.ssh
printf '%s\n' "$AUR_SSH_KEY" > ~/.ssh/aur
chmod 600 ~/.ssh/aur
ssh-keyscan -t ed25519,rsa aur.archlinux.org >> ~/.ssh/known_hosts
export GIT_SSH_COMMAND="ssh -i $HOME/.ssh/aur -o IdentitiesOnly=yes"
git clone ssh://aur@aur.archlinux.org/nanoapp-bin.git aur
cd aur
git checkout -B master
cp ../package-files/aur/PKGBUILD ../package-files/aur/.SRCINFO ../package-files/aur/nanoapp.desktop ../package-files/aur/nanoapp.svg ../package-files/aur/LICENSE .
git add -A
if git diff --cached --quiet; then echo "package unchanged"; exit 0; fi
git -c user.name=github-actions[bot] -c user.email=41898282+github-actions[bot]@users.noreply.github.com commit -m "nanoapp-bin ${GITHUB_REF_NAME#v}"
git push origin master
