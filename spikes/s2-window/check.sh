#!/bin/sh
# Spike S2: can Blood's pkg/ui carry an IDA-style window? Builds the window, measures it,
# and checks that the measurement catches three broken versions.
# measures time
#
#   ./check.sh            full run, a few minutes
#   ./check.sh --quick    under two minutes, shorter phases
#   ./check.sh --screen   also measure in a fullscreen window on your own display
#                         (it opens for about half a minute, a minute and a half without
#                         --quick; do not move the mouse over it)
#
# Needs: tools/setup.py done, a GPU with Vulkan, KWin and dbus-run-session (for the
# private compositor), wl-copy and wl-paste, Python 3.
# Exit status 0: every limit is met and every broken version was caught.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$here"

quick=
screen=
for a in "$@"; do
    case $a in
        --quick) quick=--quick ;;
        --screen) screen=yes ;;
        *) echo "use: check.sh [--quick] [--screen]" >&2; exit 2 ;;
    esac
done

# Results and logs go to memory-backed storage: writing them to a busy disk stalls the
# window being measured. Copies are kept in out/check/.
tmp=$(mktemp -d "${XDG_RUNTIME_DIR:-/tmp}/s2check.XXXXXX")
keep=$here/out/check
trap 'mkdir -p "$keep"; cp "$tmp"/*.txt "$tmp"/*.frames "$keep"/ 2>/dev/null || true; rm -rf "$tmp"' EXIT
trap 'exit 130' INT TERM

echo "== build"
./build.sh
rm -rf "$keep"
uptime | sed 's/.*load average/load average before the runs/'

fails=0
phases="scroll jump sweep names mouse graph split idle caret"

# measure NAME MODE SIZE [WRAPPER...]: one self-driven run and its verdict.
measure() {
    name=$1
    mode=$2
    size=$3
    shift 3
    extra=
    [ "$mode" = work ] && extra=--headless
    [ "$mode" != work ] && extra=--fullscreen
    if UI_FRAME_LOG="$tmp/$name.frames" timeout 300 "$@" ./run.sh $extra --size "$size" --bench "$tmp/$name.txt" $quick >"$tmp/$name.log" 2>&1; then
        # shellcheck disable=SC2086
        python3 -I tools/analyze.py "$tmp/$name.txt" "$tmp/$name.frames" --mode "$mode" --label "$name" --expect $phases ||
            fails=$((fails + 1))
    else
        echo "== $name: the run itself failed"
        grep -v '^WARNING: radv' "$tmp/$name.log" | tail -n 10
        fails=$((fails + 1))
    fi
}

echo
echo "== without a window: the cost of whole frames"
measure headless-1440p work 2560x1440
measure headless-4k work 3840x2160

echo
echo "== the second process takes 200 ms to answer: frames must not wait for it"
echo "   (\"page wait\" counts the turns drawn while a page was still on its way)"
if S2_DELAY_MS=200 UI_FRAME_LOG="$tmp/slow-host.frames" timeout 200 ./run.sh --headless --size 2560x1440 --bench "$tmp/slow-host.txt" --only sweep $quick >"$tmp/slow-host.log" 2>&1; then
    python3 -I tools/analyze.py "$tmp/slow-host.txt" "$tmp/slow-host.frames" --mode work --label slow-host --expect sweep ||
        fails=$((fails + 1))
else
    echo "the run with a slow host failed"
    fails=$((fails + 1))
fi

echo
echo "== input does what it should (real events through the window host, no window)"
if timeout 200 ./run.sh --headless --size 2560x1440 --selftest "$tmp/selftest.txt" >"$tmp/selftest.log" 2>&1 &&
    [ -s "$tmp/selftest.txt" ]; then
    total=$(grep -c . "$tmp/selftest.txt")
    bad=$(grep -c '^FAIL' "$tmp/selftest.txt" || true)
    grep '^FAIL' "$tmp/selftest.txt" || true
    echo "$((total - bad)) of $total checks ok"
    [ "$bad" -eq 0 ] && [ "$total" -ge 20 ] || fails=$((fails + 1))
else
    echo "the self-test did not finish"
    grep -v '^WARNING: radv' "$tmp/selftest.log" | tail -n 10
    fails=$((fails + 1))
fi

echo
if command -v kwin_wayland >/dev/null && command -v dbus-run-session >/dev/null; then
    echo "== a real Wayland window in a private compositor (virtual 60 Hz screen)"
    measure nested-1440p virtual 2560x1440 tools/nested.sh 2560 1440
    if command -v wl-copy >/dev/null && command -v wl-paste >/dev/null; then
        mkdir "$tmp/clip"
        tools/nested.sh 1600 1000 tools/clipboard.sh "$tmp/clip" || fails=$((fails + 1))
    else
        echo "clipboard: NOT RUN, wl-copy and wl-paste are missing"
        fails=$((fails + 1))
    fi
else
    echo "NOT RUN: no kwin_wayland or dbus-run-session, so no real window was measured"
    fails=$((fails + 1))
fi

if [ -n "$screen" ]; then
    echo
    echo "== a fullscreen window on this display"
    measure screen screen 2560x1440
fi

echo
echo "== broken versions: each must be caught"
# caught NAME EXPECTED-TEXT PHASE DELAY_MS
caught() {
    name=$1
    want=$2
    phase=$3
    if ! S2_BREAK=$name S2_DELAY_MS=$4 UI_FRAME_LOG="$tmp/$name.frames" timeout 120 ./run.sh --headless --size 2560x1440 --bench "$tmp/$name.txt" --only "$phase" $quick >"$tmp/$name.log" 2>&1; then
        echo "broken '$name': the run itself failed"
        fails=$((fails + 1))
        return
    fi
    if verdict=$(python3 -I tools/analyze.py "$tmp/$name.txt" "$tmp/$name.frames" --mode work --expect "$phase"); then
        echo "broken '$name': NOT CAUGHT"
        echo "$verdict"
        fails=$((fails + 1))
    elif printf '%s\n' "$verdict" | grep -q "NOT MET: .*$want"; then
        echo "broken '$name': caught: $(printf '%s\n' "$verdict" | grep "NOT MET: .*$want" | head -n 1 | sed 's/.*NOT MET: //')"
    else
        echo "broken '$name': failed for another reason"
        echo "$verdict"
        fails=$((fails + 1))
    fi
}
caught block "turns under" jump 50 # waits for each page before drawing; the host answers after 50 ms
caught busy "CPU while idle" idle 0 # redraws all the time
caught leak "memory grew" sweep 0 # never lets go of a page

echo
uptime | sed 's/.*load average/load average after the runs/'
if [ "$fails" -eq 0 ]; then
    echo "PASS"
else
    echo "FAIL: $fails checks not met"
    exit 1
fi
