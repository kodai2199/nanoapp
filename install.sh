#!/bin/sh
# NanoApp installer for macOS and Linux. Run it with:
#
#   curl -LsSf https://raw.githubusercontent.com/kodai2199/nanoapp/master/install.sh | sh
#
# Steps, one printed line each; it stops at the first one that fails, says why and gives the line to run
# again. The same line a second time repairs a broken install and updates to the newest release.
#   1. uv: the one on PATH (or $UV); else uv's own installer, which writes only in your folders.
#   2. The version: $NANOAPP_VERSION (0.7.0 or v0.7.0) or the newest release. Never master.
#   3. The release's constraints.txt: the versions the release was tested with.
#   4. uv tool install of that release, with its own Python 3.14.
#   5. nanoapp --shortcuts: the icon (skipped when NANOAPP_NO_SHORTCUTS=1).
#   6. Start NanoApp (skipped when NANOAPP_NO_START=1).
# For CI only: NANOAPP_SOURCE is a whole requirement ("nanoapp @ git+https://...@<sha>") and
# NANOAPP_CONSTRAINTS a local file; they replace steps 2 and 3.
#
# Uninstall (never touches your data folder):
#   nanoapp --shortcuts remove
#   uv tool uninstall nanoapp

REPO=kodai2199/nanoapp
LINE="curl -LsSf https://raw.githubusercontent.com/$REPO/master/install.sh | sh"
STEP=start
WORK=

say() { printf '%s\n' "$*"; }

help() {
    cat <<EOF
NanoApp installer. Run:
  $LINE

Environment (all optional):
  NANOAPP_VERSION=0.7.0     install this release instead of the newest
  NANOAPP_NO_SHORTCUTS=1    do not make the icon
  NANOAPP_NO_START=1        do not start NanoApp at the end
  UV=/path/to/uv            use this uv

The same line again repairs a broken install and updates it.

Uninstall (never touches your data folder):
  nanoapp --shortcuts remove
  uv tool uninstall nanoapp
EOF
}

cleanup() {
    if [ -n "$WORK" ]; then
        rm -rf "$WORK"
    fi
}

# fail <why> [<detail file>]: the step, why, and the line to run again; then stop.
fail() {
    printf 'FAILED  %s\n  %s\n' "$STEP" "$1" >&2
    if [ -n "${2:-}" ] && [ -s "$2" ]; then
        tail -n 15 "$2" | sed 's/^/  | /' >&2
    fi
    printf 'Run it again:\n  %s\n' "$LINE" >&2
    exit 1
}

case "${1:-}" in
    -h | --help)
        help
        exit 0
        ;;
esac

trap cleanup EXIT HUP INT TERM
WORK=$(mktemp -d "${TMPDIR:-/tmp}/nanoapp-install.XXXXXX") || fail "no temporary folder"

# get <url> <file>: stdin is the script itself when piped, so no command may read it.
get() {
    curl -fsSL --retry 3 -o "$2" "$1" </dev/null
}

# -- 1. uv --------------------------------------------------------------------------------------
STEP="uv"
UV_BIN=
if [ -n "${UV:-}" ] && [ -x "$UV" ]; then
    UV_BIN=$UV
elif command -v uv >/dev/null 2>&1; then
    UV_BIN=$(command -v uv)
fi
if [ -n "$UV_BIN" ]; then
    say "ok   uv $("$UV_BIN" --version </dev/null | cut -d' ' -f2) ($UV_BIN)"
else
    command -v curl >/dev/null 2>&1 || fail "curl is needed to download uv and NanoApp, and is not installed"
    get https://astral.sh/uv/install.sh "$WORK/uv-install.sh" || fail "could not download uv's installer from astral.sh"
    sh "$WORK/uv-install.sh" >"$WORK/uv.log" 2>&1 </dev/null || fail "uv's installer failed" "$WORK/uv.log"
    for dir in "${UV_INSTALL_DIR:-}" "${XDG_BIN_HOME:-}" "$HOME/.local/bin" "$HOME/.cargo/bin"; do
        if [ -n "$dir" ] && [ -x "$dir/uv" ]; then
            UV_BIN=$dir/uv
            break
        fi
    done
    [ -n "$UV_BIN" ] || fail "uv's installer ran but left no uv in $HOME/.local/bin" "$WORK/uv.log"
    say "ok   uv $("$UV_BIN" --version </dev/null | cut -d' ' -f2) (installed in $(dirname "$UV_BIN"))"
fi

# -- 2. version, 3. constraints -----------------------------------------------------------------
STEP="version"
TAG=
if [ -n "${NANOAPP_SOURCE:-}" ]; then
    REQUIREMENT=$NANOAPP_SOURCE
    LABEL="from NANOAPP_SOURCE"
else
    if [ -n "${NANOAPP_VERSION:-}" ]; then
        TAG=v${NANOAPP_VERSION#v}
    else
        # The newest release is where /releases/latest redirects (sdk-v* releases are never the latest).
        command -v curl >/dev/null 2>&1 || fail "curl is needed to download NanoApp, and is not installed"
        TAG=$(curl -sS -o /dev/null -w '%{redirect_url}' "https://github.com/$REPO/releases/latest" </dev/null) ||
            fail "could not reach github.com to find the newest release"
        TAG=${TAG##*/}
    fi
    case "$TAG" in
        v[0-9]*) ;;
        *) fail "no NanoApp release found (looked for ${NANOAPP_VERSION:-the newest}); say which with NANOAPP_VERSION=0.7.0" ;;
    esac
    REQUIREMENT="nanoapp @ git+https://github.com/$REPO@$TAG"
    LABEL=${TAG#v}
fi

CONSTRAINTS=
if [ -n "${NANOAPP_CONSTRAINTS:-}" ]; then
    CONSTRAINTS=$NANOAPP_CONSTRAINTS
    [ -f "$CONSTRAINTS" ] || fail "NANOAPP_CONSTRAINTS names a file that does not exist: $CONSTRAINTS"
elif [ -n "$TAG" ]; then
    STEP="constraints for $TAG"
    CONSTRAINTS=$WORK/constraints.txt
    get "https://github.com/$REPO/releases/download/$TAG/constraints.txt" "$CONSTRAINTS" ||
        fail "could not download constraints.txt of release $TAG (is there such a release?)"
fi

# -- 4. NanoApp ---------------------------------------------------------------------------------
STEP="NanoApp $LABEL"
say "...  NanoApp $LABEL with its own Python 3.14 (downloads Python and Qt: a few minutes the first time)"
if [ -n "$CONSTRAINTS" ]; then
    "$UV_BIN" tool install --python 3.14 --force --constraints "$CONSTRAINTS" "$REQUIREMENT" \
        >"$WORK/install.log" 2>&1 </dev/null || fail "uv tool install failed" "$WORK/install.log"
else
    "$UV_BIN" tool install --python 3.14 --force "$REQUIREMENT" \
        >"$WORK/install.log" 2>&1 </dev/null || fail "uv tool install failed" "$WORK/install.log"
fi
BIN_DIR=$("$UV_BIN" tool dir --bin </dev/null) || fail "uv could not say where it keeps tool programs"
NANOAPP=$BIN_DIR/nanoapp
[ -x "$NANOAPP" ] || fail "uv installed NanoApp but there is no $NANOAPP"
say "ok   NanoApp $LABEL (Python 3.14 included)"

# -- 5. icon ------------------------------------------------------------------------------------
if [ "${NANOAPP_NO_SHORTCUTS:-}" = 1 ]; then
    say "--   icon skipped (NANOAPP_NO_SHORTCUTS=1)"
else
    STEP="icon"
    "$NANOAPP" --shortcuts >"$WORK/shortcuts.log" 2>&1 </dev/null || fail "nanoapp --shortcuts failed" "$WORK/shortcuts.log"
    say "ok   Icon in the application menu"
fi

# -- 6. start -----------------------------------------------------------------------------------
if [ "${NANOAPP_NO_START:-}" = 1 ]; then
    say "--   not started (NANOAPP_NO_START=1)"
else
    STEP="start"
    say "Starting NanoApp..."
    nohup "$NANOAPP" </dev/null >/dev/null 2>&1 &
fi
