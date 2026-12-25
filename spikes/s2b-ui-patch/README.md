# Our patched copy of Blood's UI package

The `pkg/ui` in Blood 0.0.23 does not pass right or middle clicks to an app on Linux, and drops
horizontal scrolling, and draws Chinese and Japanese as boxes. This folder makes a copy of the
released package with four small patches.
Blood is MIT licensed, Copyright (c) 2026 Anomaly; see `patches/BLOOD-LICENSE`. The copy keeps the
licence files.

## Use it

    spikes/s2b-ui-patch/make-ui.sh DEST APP_DIR...

`DEST` becomes a Blood workspace holding `pkg/ui`, `pkg/abi` and a copy of each app folder. It is
rebuilt on every run, so edit your sources where they are, not in `DEST`. Put it under an `out/`
folder. An app asks for the package like this, with no `source` and no `allow_callbacks`:

    deps: [ Dep { name: "ui", allow_ffi: true } ]

Then `cd DEST && blood build app.main -o ../app`.

The copy must be inside the app's workspace. As a downloaded dependency it fails: Blood refuses C
headers from outside the package (our wgpu-native), and
[issue 229](https://github.com/anomalyco/blood/issues/229) breaks the Linux build of `ui` there.

Not copied: the nested packages `ui.desktop`, `ui.terminal`, `ui.web`, `ui.android`,
`ui.inbox` and `ui.examples`. To use one, take it out of `UNUSED` in `make-ui.sh`.

## Patches

| Patch | Fixes | From | Lines of code changed |
|---|---|---|---|
| 0001 | right and middle click, Wayland and X11 | Blood commit `5e1ab940` | 57 |
| 0002 | horizontal scroll, Wayland | ours | 9 |
| 0003 | horizontal scroll, X11 (needs 0001) | ours | 7 |
| 0004 | Chinese, Japanese and Korean text, through a second fallback font | ours | see the patch |
| 0005 | the mouse's back and forward buttons, Wayland and X11 (needs 0001) | ours | 19 |

They also change Blood's tests where the old behaviour was pinned.

## Check

    spikes/s2b-ui-patch/check.sh [--quick]

It builds `probe/`, runs it inside a private, invisible KWin with its own D-Bus and home folder,
sends pointer input through KWin's fake-input protocol, and compares the events the app printed.
The Wayland run uses a native window. The X11 run uses a second Xwayland inside the same KWin,
with no window manager. It then leaves patches out and expects exactly the matching events to go
missing. The full run also runs Blood's own Linux host and text field tests.

Needs `tools/setup.py` done, KWin, Xwayland, `dbus-run-session`, `wayland-scanner`, a GPU with
Vulkan, `git`, `patch` and `curl`. Offline: set `SYRINGE_BLOOD_REPO` and `SYRINGE_FAKE_INPUT_XML`
to local copies.

Last result: all 12 events on both backends, full run about 90 s, quick run about 25 s.

**Not covered:** a physical mouse or touchpad and the step from the kernel's input devices into the
compositor; GNOME or other compositors; a real X11 session with a window manager. To try a real
mouse, run this and click in the window that opens:

    spikes/s2b-ui-patch/run-probe.sh

## At a Blood update

1. Nothing to change here: the release comes from `tools/deps.json`, which `tools/deps.py update`
   moves together with the compiler. That update runs `check.sh --quick` and goes back to the old
   version if a patch no longer applies.
2. If a patch does not apply, the script names it. A patch that is "previously applied" is now in
   Blood: delete it. Otherwise redo it against the new source.
3. Run `check.sh`.
