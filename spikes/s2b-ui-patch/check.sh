#!/bin/sh
# Fetch Blood's ui package, patch it, build the probe against it, send the probe
# pointer input inside a private compositor, and compare what it received.
#
#   check.sh           everything, from a fresh download, with every patch left out in turn
#   check.sh --quick   patched and unpatched only, reusing the download
#
# Needs: tools/setup.py done, KWin (kwin_wayland), Xwayland, dbus-run-session,
# wayland-scanner, the Wayland client headers, a GPU with Vulkan, git, patch, curl.
# Nothing is shown on, or sent to, the desktop you are using.
# SYRINGE_BLOOD_REPO and SYRINGE_FAKE_INPUT_XML name local copies, to run offline.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$here"
quick=
case "${1-}" in
    --quick) quick=1 ;;
    '') ;;
    *) echo "usage: check.sh [--quick]" >&2; exit 2 ;;
esac
start=$(date +%s)
stop() { echo "check: $*" >&2; exit 1; }

[ -f ../../.tools/env.sh ] || stop "run tools/setup.py first"
. ../../.tools/env.sh
export BLOOD_THREADS=4
for c in kwin_wayland Xwayland dbus-run-session wayland-scanner cc git patch curl; do
    command -v "$c" >/dev/null || stop "$c is not installed"
done

[ -n "$quick" ] || rm -rf out
mkdir -p out

# KDE's fake-input protocol (LGPL-2.1-or-later). The version is pinned in deps.json.
pin() { python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))[sys.argv[2]][sys.argv[3]])' "$@"; }
xml=out/fake-input.xml
if [ -n "${SYRINGE_FAKE_INPUT_XML-}" ]; then
    cp "$SYRINGE_FAKE_INPUT_XML" $xml
elif ! echo "$(pin deps.json fake-input sha256)  $xml" | sha256sum -c --status - 2>/dev/null; then
    curl -sfL -o $xml "$(pin deps.json fake-input url)" ||
        stop "cannot download fake-input.xml"
fi
echo "$(pin deps.json fake-input sha256)  $xml" | sha256sum -c --quiet - ||
    stop "fake-input.xml has the wrong hash"
wayland-scanner client-header $xml out/fake-input.h
wayland-scanner private-code $xml out/fake-input.c
cc -std=c11 -Wall -Wextra -Werror -Iout inject.c out/fake-input.c -o out/inject -lwayland-client -lm

# The test compositor puts its socket under this folder, and Linux allows 107 bytes for the path:
# 34 for our part and the rest for TMPDIR.
tmp=${TMPDIR:-/tmp}
[ "$(printf %s "$tmp" | wc -c)" -le 73 ] || { echo "check: TMPDIR is too long for a socket path (73 bytes at most): $tmp" >&2; exit 2; }
run=$(mktemp -d "$tmp/s2b.XXXXXX")
trap 'rm -rf "$run"' EXIT
failed=0

# build NAME SKIPPED_PATCHES...  -> out/probe-NAME
build() {
    name=$1
    shift
    mkdir -p "out/patches-$name"
    rm -f "out/patches-$name"/*.patch
    cp patches/*.patch "out/patches-$name/"
    for skip in "$@"; do rm "out/patches-$name/$skip"-*.patch; done
    ./make-ui.sh --patches "out/patches-$name" "out/ui-$name" probe >"out/build-$name.log" 2>&1 ||
        { cat "out/build-$name.log" >&2; stop "cannot make the copy for $name"; }
    # --dev, because release builds drop the probe's dbg lines.
    (cd "out/ui-$name" && blood build --dev probe.main -o "../probe-$name") >>"out/build-$name.log" 2>&1 ||
        { cat "out/build-$name.log" >&2; stop "cannot build $name"; }
}

# receive NAME BACKEND -> the events, one line, in "got"
receive() {
    dir=$(mktemp -d "$run/XXXXXX")
    mkdir -m 700 "$dir/run" "$dir/user"
    # A private D-Bus, home and runtime folder: this KWin cannot see the real session.
    env -u DISPLAY -u WAYLAND_DISPLAY -u XAUTHORITY -u DBUS_SESSION_BUS_ADDRESS \
        HOME="$dir/user" XDG_RUNTIME_DIR="$dir/run" XDG_CONFIG_HOME="$dir/user/config" \
        XDG_CACHE_HOME="$dir/user/cache" XDG_DATA_HOME="$dir/user/data" \
        KWIN_WAYLAND_NO_PERMISSION_CHECKS=1 \
        timeout -k 5 45 dbus-run-session -- kwin_wayland --virtual --width 1024 --height 768 \
        --socket s2b-virtual --no-lockscreen --no-global-shortcuts --no-kactivities \
        --exit-with-session "'$here/session.sh' $2 '$here/out/probe-$1' '$here/out/inject' '$dir/log'" \
        >"$dir/kwin.log" 2>&1 || true
    cp "$dir/kwin.log" "out/kwin-$1-$2.log"
    cp "$dir/log" "out/events-$1-$2.log" 2>/dev/null || : >"out/events-$1-$2.log"
    got=$(sed -n 's/^.*: EV //p' "out/events-$1-$2.log" | tr '\n' ',')
}

# The steps session.sh sends, and what each should become.
right='down 1,up 1,' middle='down 2,up 2,' left='pressed,down 0,up 0,'
vertical='wheel 0 24,wheel 0 -24,' horizontal='wheel 24 0,wheel -24 0,'
all="ready,$right$middle$left$vertical$horizontal"

# want NAME BACKEND EXPECTED: the run must have given exactly this.
want() {
    receive "$1" "$2"
    if [ "$got" = "$3" ]; then
        if [ "$3" = "$all" ]; then verdict="all $(echo "$3" | tr -cd , | wc -c) events"
        else verdict="caught: not the full list"; fi
        echo "ok    $1 on $2: $verdict"
    else
        echo "FAIL  $1 on $2"
        echo "      expected $3"
        echo "      got      $got"
        echo "      logs: out/events-$1-$2.log out/kwin-$1-$2.log"
        failed=1
    fi
    [ -z "${SHOW-}" ] || echo "      $got"
}

build patched
want patched wayland "$all"
want patched x11 "$all"

# Every patch missing: the released package. Each line lost must be noticed.
build stock 0001 0002 0003 0004
want stock wayland "ready,$left$vertical"
want stock x11 "ready,$left$vertical"

if [ -z "$quick" ]; then
    build only-0002 0001 0003 0004
    want only-0002 wayland "ready,$left$vertical$horizontal"
    want only-0002 x11 "ready,$left$vertical"
    build no-0002 0002
    want no-0002 wayland "ready,$right$middle$left$vertical"
    want no-0002 x11 "$all"
    build no-0003 0003
    want no-0003 wayland "$all"
    want no-0003 x11 "ready,$right$middle$left$vertical"
fi

# Blood's own tests of the Linux host and the text field, on the patched copy and
# on the unpatched one. The patched copy may not fail a test that the other passes.
# (Some fail on both here: they want warnings-free compiles that our clang wrapper
# does not give.)
if [ -z "$quick" ]; then
    mkdir -p out/shim
    printf '#!/bin/sh\nexec "%s" "$@"\n' "$BLOOD_CC" >out/shim/clang-23
    chmod +x out/shim/clang-23
    for name in patched stock; do
        (cd "out/ui-$name" && PATH="$here/out/shim:$PATH" blood test pkg/ui/linux_shell_tests.blood) >"out/upstream-$name.log" 2>&1 || true
        sed -n 's/ (depth [0-9]*, .*) native$//p' "out/upstream-$name.log" | sort >"out/upstream-$name.failed"
        echo "      upstream Linux host tests, $name: $(grep -o 'picked=.*' "out/upstream-$name.log" | tail -1)"
    done
    passed=$(sed -n 's/.* passed=\([0-9]*\).*/\1/p' out/upstream-patched.log | tail -1)
    new=$(comm -23 out/upstream-patched.failed out/upstream-stock.failed)
    if [ -z "$new" ] && [ "${passed:-0}" -ge 50 ]; then
        echo "ok    the patches break none of Blood's Linux host tests"
    else
        echo "FAIL  Blood's Linux host tests: passed=${passed:-none}, newly failing: $new"; failed=1
    fi
    if (cd out/ui-patched && blood test pkg/ui/text_field_tests.blood) >out/upstream-field.log 2>&1; then
        echo "ok    Blood's text field tests: $(grep -o 'passed=[0-9]*' out/upstream-field.log | tail -1)"
    else
        echo "FAIL  Blood's text field tests, see out/upstream-field.log"; failed=1
    fi
fi

# A patch that does not apply stops the script and leaves nothing behind.
# 0003 builds on 0001, so leaving only 0001 out gives such a patch.
mkdir -p out/patches-broken
rm -f out/patches-broken/*.patch
cp patches/0002-*.patch patches/0003-*.patch out/patches-broken/
rm -rf out/ui-broken
if ./make-ui.sh --patches out/patches-broken out/ui-broken probe >out/broken.log 2>&1; then
    echo "FAIL  a patch that does not apply was accepted"; failed=1
elif grep -q 'PATCH DOES NOT APPLY: 0003-' out/broken.log && [ ! -e out/ui-broken ]; then
    echo "ok    a patch that does not apply is refused"
else
    echo "FAIL  wrong failure for a patch that does not apply:"; cat out/broken.log; failed=1
fi

echo
echo "package: $(du -sk out/ui-patched/pkg/ui | cut -f1) KiB, $(find out/ui-patched/pkg/ui -type f | wc -l) files; patches: $(cat patches/*.patch | grep -c '^[+-][^+-]') changed lines"
echo "time: $(($(date +%s) - start)) s"
[ $failed = 0 ] && echo "PASS" || echo "FAIL"
exit $failed
