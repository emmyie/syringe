# Spike S2: can Blood's UI package carry an IDA-style window?

An experiment, not the application. It is a window with a function list, a disassembly
listing of 10,002,900 rows, coloured C, a hex pane, a control-flow graph (300 blocks, 449
edges) and splitters. All its data is made up, and comes from a **second process** over a
Unix socket, in pages.

## Try it

```
tools/setup.py                  # once, at the top of the repository
spikes/s2-window/run.sh         # builds if needed, then opens the window
```

`S2_DELAY_MS=300 spikes/s2-window/run.sh` makes the data process slow: the window should
stay smooth and fill rows in as they arrive.

| Input | What it does |
|---|---|
| click a word | marks it everywhere; puts the cursor on the row |
| double click a name, or Enter | follows it |
| right click | menu: go to, copy word, copy line |
| Esc | back (closes the menu or clears the filter first) |
| Ctrl+F, G | filter the functions; go to an address or name |
| Ctrl+C, Ctrl+V | copy the marked word or the line; go to the address in the clipboard |
| arrows, PgUp, PgDn, Home, End | move in the listing |
| Shift+wheel or a sideways wheel | scroll sideways |
| drag a splitter | resize the panes |
| graph: drag, wheel, click a block | pan, zoom, move the listing there |
| graph: F, 0, +, - | fit, back to 80 %, zoom |

## Check it

```
spikes/s2-window/check.sh            # everything, about six minutes
spikes/s2-window/check.sh --quick    # under two minutes
spikes/s2-window/check.sh --screen   # also measures in a fullscreen window on your display
```

The window drives itself (scrolling, jumping, typing, zooming, dragging) and records how
long each pass of its loop takes, from handing over an input event to the picture being
done. `check.sh` does that without a window at 2560x1440 and 3840x2160, with a slow data
process, and in a real Wayland window inside a private, invisible KWin. It also checks what
input does (20 checks), copy and paste with other programs, and that three deliberately
broken versions are caught.

Needs a GPU with Vulkan, KWin, `dbus-run-session`, `wl-copy`, `wl-paste`, `git`, `patch`
and Python 3.

## How it is built

`build.sh` uses the patched copy of `pkg/ui` from [`../s2b-ui-patch`](../s2b-ui-patch), which
also makes Chinese and Japanese names show as text and not as empty boxes. For the measurement
it applies one more patch from `patches/`: a log line for every frame the renderer draws, when
`UI_FRAME_LOG` is set.

The patch quotes lines of Blood, which is MIT licensed; the licence is in
`../s2b-ui-patch/patches/BLOOD-LICENSE`.

## What came out

Without a window, more than 99 % of passes are under 16 ms at 1440p and 4K, at most 8,400
glyphs are in a frame (the limit is 32,768), the idle window uses no measurable CPU time,
and memory does not grow while scrolling. `check.sh` prints the numbers.

The measurements in a real window depend on what else the machine is doing: on a heavily
loaded one (load average well above the 16 threads) frames come late because the program
waits for a processor, and `check.sh` then fails. Run it on a quiet machine.

Not covered: typing through an input method (needed to *type* Chinese or Japanese; showing
and pasting it works), a real mouse, touchpad or keyboard, desktops other than KDE, and X11.
