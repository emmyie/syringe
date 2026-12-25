#!/usr/bin/env python3
"""Compare instruction lengths with objdump, an unrelated decoder.

usage: objdump_compare.py ZX WORKDIR PROGRAM...
For every instruction objdump finds in .text, ask our decoder for the length at the
same address. Each difference must fall under an explained rule below; anything else
fails the run.
"""
import collections
import pathlib
import re
import subprocess
import sys

LINE = re.compile(r"^\s*([0-9a-f]+):\t((?:[0-9a-f]{2} )+)\s*\t?(.*)$")
PREFIXES = {0x26, 0x2e, 0x36, 0x3e, 0x64, 0x65, 0x66, 0x67, 0xf0, 0xf2, 0xf3} | set(range(0x40, 0x50))


LABEL = re.compile(r"^([0-9a-f]+) <.*>:$")


def listing(path, labels):
    out = subprocess.run(["objdump", "-d", "-z", "-w", "--insn-width=16", "-j", ".text", path],
                         check=True, capture_output=True, text=True).stdout
    for line in out.splitlines():
        label = LABEL.match(line)
        if label:
            labels.add(int(label[1], 16))
        m = LINE.match(line)
        if m:
            yield int(m[1], 16), bytes.fromhex(m[2].replace(" ", "")), m[3].strip()


def explain(rows, i, length, status, labels):
    """The reason two decoders differ at rows[i], or None."""
    address, raw, text = rows[i]
    if "(bad)" in text:
        # objdump says these bytes are no instruction.
        return "both reject the bytes (they count the skipped bytes differently)" if status else None
    if status:
        return None
    if raw[0] == 0x9b and len(raw) > 1 and length == 1:
        # fwait is its own instruction; objdump joins it to the x87 instruction after it.
        return "objdump joins fwait (9B) to the next instruction"
    if length > len(raw) and address + len(raw) in labels:
        # objdump never lets an instruction run past the start of a symbol.
        return "objdump cuts the instruction off where a symbol starts"
    if length > len(raw) and all(b in PREFIXES for b in raw):
        # objdump prints prefixes it considers unused on lines of their own. Put the
        # lines back together: they must add up to exactly our length.
        joined = 0
        for _, part, _ in rows[i:i + 15]:
            joined += len(part)
            if joined >= length:
                break
            if not all(b in PREFIXES for b in part):
                return None
        if joined == length:
            return "objdump prints unused prefixes on lines of their own"
    return None


def main():
    zx, work, programs = sys.argv[1], pathlib.Path(sys.argv[2]), sys.argv[3:]
    total = differ = unexplained = 0
    reasons = collections.Counter()
    examples = {}
    for program in programs:
        labels = set()
        rows = list(listing(program, labels))
        (work / "addresses").write_text("".join(f"{a}\n" for a, _, _ in rows))
        subprocess.run([zx, "lengths", program, work / "addresses", work / "lengths"], check=True)
        ours = {}
        for line in (work / "lengths").read_text().splitlines():
            parts = line.split(" ")
            ours[int(parts[0])] = (int(parts[1]), int(parts[2]), parts[3] if len(parts) > 3 else "")
        if len(ours) != len(rows):
            sys.exit(f"compare: {program}: asked {len(rows)} addresses, got {len(ours)}")
        here = 0
        for i, (address, raw, text) in enumerate(rows):
            length, status, name = ours[address]
            if status == 0 and length == len(raw) and "(bad)" not in text:
                continue
            here += 1
            why = explain(rows, i, length, status, labels)
            if why is None:
                unexplained += 1
                why = "UNEXPLAINED"
            reasons[why] += 1
            examples.setdefault(why, []).append(
                f"{pathlib.Path(program).name} {address:x}: {raw.hex(' ')}  objdump {len(raw)} '{text}'  "
                f"ours {length} status {status} {name}")
        total += len(rows)
        differ += here
        print(f"compare {program}: instructions={len(rows)} differences={here}")
    for why, n in reasons.most_common():
        print(f"  {n} x {why}")
        for example in examples[why][: 40 if why == "UNEXPLAINED" else 2]:
            print(f"      {example}")
    print(f"compare: instructions={total} differences={differ} unexplained={unexplained}")
    return 1 if unexplained or not total else 0


if __name__ == "__main__":
    sys.exit(main())
