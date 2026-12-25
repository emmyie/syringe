#!/bin/sh
# Make a patched copy of Blood's UI package.
#
#   make-ui.sh [--patches DIR] DEST [APP_DIR...]
#
# DEST becomes a Blood workspace: DEST/pkg/ui and DEST/pkg/abi are Blood's released
# source with our patches, and every APP_DIR (a folder with a package.blood) is copied
# beside them. An app depends on the copy with
#
#   deps: [ Dep { name: "ui", allow_ffi: true } ]
#
# The copy has to sit inside the app's workspace: Blood refuses to compile a downloaded
# package against C headers outside it (our wgpu-native is one), and the package
# lists its files relative to the workspace root.
#
# Environment: SYRINGE_BLOOD_REPO names another place to fetch Blood from (a mirror).
set -eu

# pkg/verify is only used by the tests of ui, but `blood check` refuses the workspace without it.
FILES="LICENSE THIRD-PARTY-NOTICES.md UNICODE-LICENSE.txt pkg/ui pkg/abi pkg/verify"
# Nested packages of ui that we do not use. Left in, the workspace would want their
# dependencies too.
UNUSED="android desktop examples inbox terminal web"

fail() { echo "make-ui: $*" >&2; exit 1; }

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)

# The same release as the compiler, from the project's pin file. A commit id is a hash of the
# content, and Git checks it when it fetches.
pin() { python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["blood"][sys.argv[2]])' "$here/../../tools/deps.json" "$1"; }
COMMIT=$(pin commit)
VERSION=$(pin version)

patches=$here/patches
if [ "${1-}" = --patches ]; then
    patches=$(CDPATH= cd -- "$2" && pwd) || fail "no patch folder $2"
    shift 2
fi
[ $# -ge 1 ] || fail "usage: make-ui.sh [--patches DIR] DEST [APP_DIR...]"
dest=$1
shift

# Only ever replace a folder that this script made.
if [ -e "$dest" ] && [ ! -e "$dest/.made-by-make-ui" ]; then
    fail "$dest exists and was not made by this script; remove it yourself"
fi

src=$here/out/blood-src
if ! git -C "$src" cat-file -e "$COMMIT^{commit}" 2>/dev/null; then
    repo=${SYRINGE_BLOOD_REPO:-https://github.com/anomalyco/blood.git}
    echo "make-ui: fetching Blood $COMMIT from $repo"
    mkdir -p "$src"
    git -C "$src" init -q
    git -C "$src" fetch -q --depth 1 "$repo" "$COMMIT" || fail "cannot fetch Blood from $repo"
fi

mkdir -p "$(dirname -- "$dest")"
tmp=$(mktemp -d "$dest.part.XXXXXX")
trap 'rm -rf "$tmp"' EXIT
# shellcheck disable=SC2086
git -C "$src" archive "$COMMIT" $FILES | tar -x -C "$tmp"

applied=
for p in "$patches"/*.patch; do
    [ -e "$p" ] || continue
    # GNU patch, not git apply: inside another repository git apply can skip files
    # without saying so. No fuzz: the context has to match exactly.
    if ! log=$(patch -d "$tmp" -p1 --fuzz=0 --forward --batch --no-backup-if-mismatch -r - <"$p" 2>&1); then
        fail "PATCH DOES NOT APPLY: ${p##*/}
$log
Nothing was written to $dest. See README.md, \"At a Blood update\"."
    fi
    applied="$applied ${p##*/}"
done

for d in $UNUSED; do rm -rf "$tmp/pkg/ui/$d"; done
cp "$tmp/LICENSE" "$tmp/pkg/ui/LICENSE"
{
    echo "Blood's pkg/ui at commit $COMMIT ($VERSION), MIT licence (see LICENSE)."
    echo "Changed by these patches:${applied:- none}"
} >"$tmp/pkg/ui/PATCHED.txt"

members='"pkg/**"'
for app in "$@"; do
    [ -f "$app/package.blood" ] || fail "no package.blood in $app"
    name=$(basename -- "$(CDPATH= cd -- "$app" && pwd)")
    [ ! -e "$tmp/$name" ] || fail "two folders named $name"
    cp -R -- "$app" "$tmp/$name"
    members="\"$name\", $members"
done
printf 'Workspace {\n    members: [%s]\n}\n' "$members" >"$tmp/workspace.blood"
touch "$tmp/.made-by-make-ui"

rm -rf -- "$dest"
mv -- "$tmp" "$dest"
trap - EXIT
echo "make-ui: $dest (patches:${applied:- none})"
