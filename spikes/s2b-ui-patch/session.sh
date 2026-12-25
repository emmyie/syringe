#!/bin/sh
# Runs inside the private KWin: starts the probe, waits for its window, sends the
# input, then stops the probe. Arguments: BACKEND PROBE INJECT LOG
backend=$1 probe=$2 inject=$3 log=$4
xpid=
if [ "$backend" = x11 ]; then
    # A second X server of our own, drawn as one full-screen window of the private
    # KWin, so the probe's X11 code runs. It has no window manager: the probe's
    # window sits in the top left corner.
    num=$log.display
    Xwayland -displayfd 3 -geometry 1024x768 -fullscreen 3>"$num" >"$log.xwayland" 2>&1 &
    xpid=$!
    i=0
    while [ ! -s "$num" ] && [ $i -lt 100 ]; do i=$((i + 1)); sleep 0.1; done
    [ -s "$num" ] || { echo "session: no Xwayland" >"$log"; kill $xpid; exit 1; }
    cx=240 cy=160
    env -u WAYLAND_DISPLAY DISPLAY=":$(cat "$num")" "$probe" >"$log" 2>&1 &
else
    # The window opens in the middle of the 1024x768 screen.
    cx=512 cy=384
    env -u DISPLAY "$probe" >"$log" 2>&1 &
fi
pid=$!

stop() {
    kill $pid 2>/dev/null
    wait $pid 2>/dev/null
    if [ -n "$xpid" ]; then kill $xpid 2>/dev/null; wait $xpid 2>/dev/null; fi
}

# Wiggle the pointer until the window answers.
i=0
while ! grep -q 'EV ready' "$log" 2>/dev/null; do
    i=$((i + 1))
    if [ $i -gt 60 ] || ! kill -0 $pid 2>/dev/null; then
        echo "session: the probe never saw the pointer" >>"$log"
        stop
        exit 1
    fi
    "$inject" move:$((cx - 12 + i % 2 * 8)):$cy
done

# 272 left, 273 right, 274 middle; axis 0 vertical, 1 horizontal.
"$inject" move:$cx:$cy sleep:200 \
    click:273 click:274 click:272 \
    move:$cx:$((cy + 86)) click:272 \
    axis:0:10 axis:0:-10 axis:1:10 axis:1:-10 \
    sleep:700
stop
exit 0
