#!/bin/sh
# Copy and paste between our window and another program (wl-copy and wl-paste), both
# ways. Run it inside a Wayland session (see nested.sh). Exit status 0: all three worked.
#
#   clipboard.sh WORKDIR
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
report=$1/clip.txt
rm -f "$report" "$report.go1" "$report.go2"

# The other program's waits are bounded, so a broken window cannot hang the check.
wait_for() {
    n=0
    until grep -q "$1" "$report" 2>/dev/null; do
        n=$((n + 1))
        [ $n -lt 200 ] || { echo "clipboard: the window never reported '$1'"; return 1; }
        sleep 0.1
    done
}

timeout 60 "$here/run.sh" --clip "$report" >/dev/null 2>&1 &
app=$!
ok=0
if wait_for '^copied'; then
    got=$(timeout 5 wl-paste --no-newline) || got='(wl-paste failed)'
    if [ "$got" = check_header_a092 ]; then
        echo "clipboard: wl-paste got the word we copied: $got"
    else
        echo "clipboard: FAIL, wl-paste got '$got'"; ok=1
    fi
    timeout 5 wl-copy 0x401234 >/dev/null 2>&1
    touch "$report.go1"
    if wait_for '^went'; then
        if grep -q '^went 00401234' "$report"; then
            echo "clipboard: Ctrl+V went to the address another program copied"
        else
            echo "clipboard: FAIL, after Ctrl+V: $(grep '^went' "$report")"; ok=1
        fi
        timeout 5 wl-copy 解析文件 >/dev/null 2>&1
        touch "$report.go2"
        if wait_for '^filter'; then
            line=$(grep '^filter' "$report")
            count=${line##* }
            case "$line" in
                "filter 解析文件 "*) [ "$count" -gt 0 ] && echo "clipboard: Chinese pasted into the filter, $count names match" || { echo "clipboard: FAIL, $line"; ok=1; } ;;
                *) echo "clipboard: FAIL, $line"; ok=1 ;;
            esac
        else
            ok=1
        fi
    else
        ok=1
    fi
else
    ok=1
fi
wait "$app" || true
exit $ok
