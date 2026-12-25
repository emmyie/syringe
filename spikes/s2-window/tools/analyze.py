#!/usr/bin/env python3
"""Turn the files of one self-driven run into numbers, and judge them.

    analyze.py RESULTS FRAMELOG --mode work|screen|virtual [--label TEXT] [--expect PHASE...]

RESULTS is what `s2 window --bench` wrote, FRAMELOG the renderer's log (UI_FRAME_LOG).

A "turn" is one pass of the window's loop: from just before our events are put in its queue
to the return of the pass that handled them. It holds input routing, our update, drawing,
layout, text shaping and rendering.
  work     no window: the turn also waits for the GPU to finish, and nothing waits for a
           display. This is the cost of a whole frame.
  screen   a window on a real display: the turn includes waiting for the display, so it is
           an upper bound of the frame's cost.
  virtual  a window on a virtual 60 Hz display, where every turn waits up to 16.7 ms for the
           display. Turns say nothing there; we look for missed refreshes instead.
Exit status 0: every limit is met.
"""
import argparse
import bisect
import sys

FRAME_LIMIT_US = 16000
FRAME_SHARE = 0.99
GLYPH_LIMIT = 32768
GLYPH_CLEARLY_UNDER = 24576  # three quarters
IDLE_CPU_LIMIT = 1.0  # percent of one core
MEMORY_GROWTH_LIMIT_KIB = 4096  # a sound run grows by under 1 MiB, the leaking one by megabytes a second
MISSED_REFRESH_MS = 25.0


def pct(sorted_values, p):
    return sorted_values[min(len(sorted_values) - 1, int(len(sorted_values) * p))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("results")
    ap.add_argument("framelog")
    ap.add_argument("--mode", choices=["work", "screen", "virtual"], required=True)
    ap.add_argument("--label", default="")
    ap.add_argument("--expect", nargs="*", default=[])
    a = ap.parse_args()

    frames, mem, cpu, size = {}, [], {}, None
    with open(a.results) as f:
        for line in f:
            p = line.split()
            if p[0] == "frame":
                frames.setdefault(p[1], []).append((int(p[5]), int(p[2]), int(p[4]), int(p[6]), int(p[7])))
            elif p[0] == "mem":
                mem.append((p[1], int(p[2]), int(p[3])))
            elif p[0] == "cpu":
                cpu[p[1]] = (int(p[2]), int(p[3]))
            elif p[0] == "size":
                size = f"{p[2]}x{p[3]}"
    render = []
    with open(a.framelog) as f:
        for line in f:
            if not line.startswith("#"):
                render.append([int(x) for x in line.split()])
    done = [r[0] for r in render]

    failed = []
    for phase in a.expect:
        if phase not in frames and phase not in cpu:
            failed.append(f"the {phase} phase never ran")

    print(f"== {a.label or a.mode}: window {size}, mode {a.mode}")
    if frames:
        print(f"   {'phase':7} {'turns':>6} {'p50 ms':>7} {'p99 ms':>7} {'max ms':>7} {'<16 ms':>7} {'page wait':>9}")
    for phase, v in frames.items():
        us = sorted(x[1] for x in v)
        share = sum(1 for x in us if x < FRAME_LIMIT_US) / len(us)
        waiting = sum(1 for x in v if x[2] > 0)
        print(f"   {phase:7} {len(us):6} {pct(us, .5) / 1000:7.2f} {pct(us, .99) / 1000:7.2f} {us[-1] / 1000:7.1f}"
              f" {share * 100:6.2f}% {waiting:9}")
        if a.mode != "virtual" and share < FRAME_SHARE:
            failed.append(f"{phase}: only {share * 100:.2f}% of turns under {FRAME_LIMIT_US // 1000} ms")
        # Turns in which our own thread was slow, as opposed to waiting.
        slow = [x for x in v if x[1] >= FRAME_LIMIT_US]
        if slow and a.mode != "virtual":
            print(f"           slow turns: on a processor {max(x[3] for x in slow) / 1000:.1f} ms at most,"
                  f" waiting for one {max(x[4] for x in slow) / 1000:.1f} ms at most")

    if frames:
        inside = []
        intervals = []
        for v in frames.values():
            lo, hi = v[0][0], v[-1][0] + v[-1][1] * 1000
            r = render[bisect.bisect_left(done, lo):bisect.bisect_right(done, hi)]
            inside += r
            shown = [x[0] for x in r if x[5] == 1]
            intervals += [(y - x) / 1e6 for x, y in zip(shown, shown[1:])]
        if not inside:
            failed.append("the renderer logged no frame during the measured phases")
        else:
            glyphs = max(r[3] for r in inside)
            ours = sorted(r[1] - r[2] for r in inside)
            print(f"   glyphs per frame: {glyphs} at most (limit {GLYPH_LIMIT})")
            print(f"   renderer outside surface and present: p50 {pct(ours, .5) / 1000:.2f} ms,"
                  f" p99 {pct(ours, .99) / 1000:.2f} ms (a part of the frame, not the frame)")
            if glyphs >= GLYPH_CLEARLY_UNDER:
                failed.append(f"{glyphs} glyphs in a frame, not clearly under {GLYPH_LIMIT}")
        if a.mode != "work" and intervals:
            intervals.sort()
            late = sum(1 for x in intervals if x > MISSED_REFRESH_MS)
            print(f"   time between presented frames: median {pct(intervals, .5):.1f} ms, p99 {pct(intervals, .99):.1f} ms;"
                  f" {late} of {len(intervals)} over {MISSED_REFRESH_MS:.0f} ms")
            # Here a long turn is a late one. How much of it was our own work?
            slow = [x for v in frames.values() for x in v if x[1] >= MISSED_REFRESH_MS * 1000]
            if a.mode == "virtual" and slow:
                print(f"           turns over {MISSED_REFRESH_MS:.0f} ms: on a processor {max(x[3] for x in slow) / 1000:.1f} ms at most,"
                      f" waiting for one {max(x[4] for x in slow) / 1000:.1f} ms at most")
            if a.mode == "virtual" and late / len(intervals) > 1 - FRAME_SHARE:
                failed.append(f"{late} of {len(intervals)} frames came late")
        if a.mode != "work" and not intervals:
            failed.append("no frame was presented in a window")

    for phase, (ticks, ms) in cpu.items():
        percent = ticks * 10 / ms * 100 if ms else 100.0  # a tick is 10 ms
        what = "with the filter field focused" if phase == "caret" else "nothing focused"
        print(f"   idle CPU, {what}: {percent:.2f}% of one core over {ms / 1000:.1f} s")
        if percent >= IDLE_CPU_LIMIT:
            failed.append(f"{phase}: {percent:.2f}% CPU while idle")

    by_phase = {}
    for phase, _, kib in mem:
        by_phase.setdefault(phase, []).append(kib)
    if by_phase:
        everything = [k for _, _, k in mem]
        print(f"   memory: {everything[0] / 1024:.0f} MiB at start, {max(everything) / 1024:.0f} MiB at most;  "
              + "  ".join(f"{p} {v[-1] / 1024:.0f}" for p, v in by_phase.items() if p not in ("load", "done")))
    sweep = by_phase.get("sweep", [])
    if len(sweep) >= 5:
        # After the first fifth, with the page cache full, scrolling must not cost more memory.
        growth = sweep[-1] - sweep[len(sweep) // 5]
        print(f"   memory growth while scrolling on through new pages: {growth / 1024:.1f} MiB")
        if growth > MEMORY_GROWTH_LIMIT_KIB:
            failed.append(f"memory grew by {growth / 1024:.1f} MiB while scrolling")
    elif "sweep" in a.expect:
        failed.append("too few memory samples in the sweep")

    for why in failed:
        print(f"   NOT MET: {why}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
