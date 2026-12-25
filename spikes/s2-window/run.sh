#!/bin/sh
# Start the stand-in host and the window, and stop the host when the window is gone.
#
#   ./run.sh                     open the window
#   ./run.sh [window options]    e.g. --headless --shot out/shot.png
#
# S2_DELAY_MS=200 ./run.sh       make the host answer late
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
[ -x "$here/out/s2" ] || "$here/build.sh"

dir=$(mktemp -d "${XDG_RUNTIME_DIR:-/tmp}/s2.XXXXXX")
"$here/out/s2" host "$dir/sock" "${S2_DELAY_MS:-0}" &
host=$!
cleanup() {
    kill "$host" 2>/dev/null || true
    wait "$host" 2>/dev/null || true
    rm -rf "$dir"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

"$here/out/s2" window "$dir/sock" "$@"
