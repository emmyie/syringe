#!/usr/bin/env python3
"""Build the programs of corpus.json in the tool image, with debug info kept aside as truth.

Usage: build.py OUTDIR [--only NAME ...] [--config NAME ...]
Writes OUTDIR/CONFIG/NAME (stripped), NAME.debug (with everything) and NAME.truth.json.
"""
import argparse, json, pathlib, shutil, sys

import container, fetch

HERE = pathlib.Path(__file__).resolve().parent
CORPUS = json.loads((HERE / "corpus.json").read_text())


def sources(tree, p):
    found = []
    for pattern in p["sources"]:
        hits = sorted(str(h.relative_to(tree)) for h in tree.glob(pattern))
        hits = [h for h in hits if pathlib.Path(h).name not in p["exclude"]]
        if not hits:
            sys.exit(f"build: {p['name']}: nothing matches {pattern}")
        found += hits
    return list(dict.fromkeys(found))


def build(out, programs, configs, jobs=4):
    """Build and take the truth. Returns [(config, name)]."""
    out = pathlib.Path(out).resolve()
    work = out / "src"
    lines = ["#!/bin/sh", "set -e"]
    built = []
    for p in programs:
        tree = work / p["name"]
        shutil.rmtree(tree, ignore_errors=True)
        shutil.copytree(fetch.fetch(p["name"]), tree, symlinks=True)
        for source, target in p["copy"]:
            if source == "@empty_export":
                (tree / target).write_text("#define MINIZ_EXPORT\n")
            else:
                shutil.copyfile(tree / source, tree / target)
        files = sources(tree, p)
        if p["stub_main"]:
            (tree / "s8_stub_main.c").write_text("int main(void) { return 0; }\n")
            files.append("s8_stub_main.c")
        for c in configs:
            (out / c).mkdir(parents=True, exist_ok=True)
            flags = p["cflags"].replace('"', '\\"')
            q = " ".join(f"'{f}'" for f in files)
            # Relative source paths and no build id: the same input gives the same bytes.
            command = (f"cd /work/src/{p['name']} && SOURCE_DATE_EPOCH=0 {CORPUS['configs'][c]} -g -w "
                       f"-ffile-prefix-map=/work/src=. -Wl,--build-id=none {flags} {q} {p['libs']} "
                       f"-o /work/{c}/{p['name']}.debug && strip --strip-all -o /work/{c}/{p['name']} "
                       f"/work/{c}/{p['name']}.debug && python3 -I /s8/truth.py /work/{c}/{p['name']}.debug "
                       f"/work/{c}/{p['name']}.truth.json")
            lines.append(f"echo {c}/{p['name']}")
            lines.append(f"printf '%s\\0' \"{quote(command)}\" >> /work/commands")
            built.append((c, p["name"]))
    lines.append(f"xargs -0 -n1 -P{jobs} sh -ec < /work/commands")
    (out / "commands").unlink(missing_ok=True)
    (out / "build.sh").write_text("\n".join(lines) + "\n")
    r = container.run(["sh", "/work/build.sh"], [(out, "/work", "rw"), (HERE, "/s8", "ro")])
    if r.returncode != 0:
        sys.exit(f"build failed:\n{r.stderr[-4000:]}")
    return built


def quote(text):
    """For use inside double quotes in sh."""
    for c in ("\\", '"', "$", "`"):
        text = text.replace(c, "\\" + c)
    return text


def select(only=None, configs=None):
    programs = [p for p in CORPUS["programs"] if not only or p["name"] in only]
    return programs, configs or list(CORPUS["configs"])


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--only", nargs="*")
    a.add_argument("--config", nargs="*")
    args = a.parse_args()
    print(f"built {len(build(args.out, *select(args.only, args.config)))}")
