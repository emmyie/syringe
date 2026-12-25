#!/bin/sh
# Run a command inside a private KWin with a virtual screen, so that a real Wayland window
# can be tested without anything appearing on the real screen.
#
#   nested.sh WIDTH HEIGHT COMMAND [ARG...]
#
# Exits with the command's status.
set -eu
width=$1
height=$2
shift 2

dir=$(mktemp -d "${XDG_RUNTIME_DIR:-/tmp}/s2kwin.XXXXXX")
trap 'rm -rf "$dir"' EXIT
trap 'exit 130' INT TERM
mkdir "$dir/config" "$dir/cache" "$dir/data" "$dir/run"
chmod 700 "$dir/run"

# The command goes into a script, each argument quoted.
{
    echo '#!/bin/sh'
    printf 'cd %s || exit 1\n' "'$(pwd)'"
    for a in "$@"; do printf "'%s' " "$(printf %s "$a" | sed "s/'/'\\\\''/g")"; done
    printf '>%s 2>&1\n' "'$dir/output'"
    printf 'echo $? > %s\n' "'$dir/status'"
} >"$dir/inner.sh"
chmod +x "$dir/inner.sh"

env -u WAYLAND_DISPLAY -u DISPLAY \
    XDG_RUNTIME_DIR="$dir/run" XDG_CONFIG_HOME="$dir/config" XDG_CACHE_HOME="$dir/cache" \
    XDG_DATA_HOME="$dir/data" \
    dbus-run-session -- kwin_wayland --virtual --width "$width" --height "$height" \
    --socket wayland-s2 --no-lockscreen --no-global-shortcuts --no-kactivities \
    --exit-with-session "$dir/inner.sh" >"$dir/kwin.log" 2>&1 || true

if [ ! -f "$dir/status" ]; then
    echo "nested.sh: the command never ran or never ended" >&2
    tail -n 5 "$dir/kwin.log" >&2
    exit 1
fi
grep -v '^WARNING: radv' "$dir/output" || true
exit "$(cat "$dir/status")"
