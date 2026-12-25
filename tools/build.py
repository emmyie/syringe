#!/usr/bin/env python3
"""Put the program together and build, check or test it.

usage: tools/build.py check [PACKAGE...]          blood check
       tools/build.py test [PACKAGE...] [-- ARGUMENTS OF blood test]
       tools/build.py build [syringe] [window]    release builds, into build/bin/
       tools/build.py assemble [--window]         only make the workspace, build/ws/

Without packages, check and test take all but the window, which needs Blood's UI library: name it to have it too. Its
tests talk to the stand-in host, which is built for them first.

A package is a folder of src/. Blood compiles C files only if they lie inside a package, so the sources and the
libraries pinned in src/deps.json are copied into one workspace, build/ws/. Only files that differ are written, and
files that are no longer there are removed. Archives are kept in the user's cache folder; SYRINGE_MIRROR names a
folder to take them from instead of the network. tools/setup.py must have run.

A package may depend on one of Blood's own packages (source: .Blood). src/package.lock pins them by content; they are
fetched once from Blood's repository at the compiler's tag, or from a clone of it named by SYRINGE_BLOOD_REPO.
"""
import filecmp
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC, BUILD = ROOT / "src", ROOT / "build"
WORKSPACE = BUILD / "ws"
CACHE = pathlib.Path(os.environ.get("XDG_CACHE_HOME") or pathlib.Path.home() / ".cache") / "syringe" / "archives"
# Which parts of which library a package compiles.
VENDORED = {
    "x86": {"zydis/include": "zydis/include", "zydis/src": "zydis/src", "zycore/include": "zycore/include"},
    "host": {"sqlite/sqlite3.c": "sqlite/sqlite3.c", "sqlite/sqlite3.h": "sqlite/sqlite3.h"},
}
WINDOW = "window"       # the only package that needs Blood's UI library
SKIPPED = shutil.ignore_patterns("out", "__pycache__", "*.pyc", ".blood")


def library(name):
    """The unpacked source of a pinned library. A download with the wrong hash is never unpacked."""
    pin = json.loads((SRC / "deps.json").read_text())[name]
    folder = CACHE / f"{name}-{pin['sha256'][:16]}"
    if folder.is_dir():
        return folder
    CACHE.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=CACHE) as temporary:
        temporary = pathlib.Path(temporary)
        archive = temporary / pin["url"].rsplit("/", 1)[1]
        mirror = os.environ.get("SYRINGE_MIRROR")
        if mirror:
            shutil.copyfile(pathlib.Path(mirror) / f"{name}-{archive.name}", archive)
        else:
            print(f"downloading {pin['url']}", file=sys.stderr)
            request = urllib.request.Request(pin["url"], headers={"User-Agent": "fetch"})
            with urllib.request.urlopen(request, timeout=60) as answer, open(archive, "wb") as f:
                shutil.copyfileobj(answer, f)
        got = hashlib.sha256(archive.read_bytes()).hexdigest()
        if got != pin["sha256"]:
            sys.exit(f"build: {archive.name} has the wrong hash: expected {pin['sha256']}, got {got}")
        out = temporary / "out"
        out.mkdir()
        if archive.suffix == ".zip":
            with zipfile.ZipFile(archive) as z:
                z.extractall(out)
        else:
            with tarfile.open(archive) as t:
                t.extractall(out, filter="data")
        inner = list(out.iterdir())
        if len(inner) != 1:
            sys.exit(f"build: {archive.name} does not hold exactly one folder")
        try:
            inner[0].rename(folder)
        except OSError:
            if not folder.is_dir():     # someone else was faster
                raise
    return folder


def mirror(wanted, folder):
    """Make folder hold exactly the files of wanted, {path in folder: source}, writing only what differs."""
    for path in sorted(folder.rglob("*"), reverse=True) if folder.is_dir() else []:
        inside = path.relative_to(folder)
        if ".blood" in inside.parts:
            continue
        if path.is_dir() and not path.is_symlink():
            if not any(path.iterdir()):
                path.rmdir()
        elif inside not in wanted:
            path.unlink()
    for inside, source in wanted.items():
        target = folder / inside
        if isinstance(source, bytes):
            if not target.is_file() or target.read_bytes() != source:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(source)
        elif not target.is_file() or not filecmp.cmp(source, target, shallow=False):
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)


def files_of(folder, below):
    """{path below below: file} for every file in folder that is part of the sources."""
    found = {}
    for path, folders, names in os.walk(folder):
        skipped = SKIPPED(path, folders + names)
        folders[:] = [f for f in folders if f not in skipped]
        for name in names:
            if name not in skipped:
                file = pathlib.Path(path) / name
                found[below / file.relative_to(folder)] = file
    return found


def assemble(window=False):
    wanted, members = {}, []
    for package in sorted(p.parent for p in SRC.glob("*/package.blood")):
        if package.name == WINDOW and not window:
            continue
        members.append(package.name)
        wanted |= files_of(package, pathlib.Path(package.name))
        for source, target in VENDORED.get(package.name, {}).items():
            name, inside = source.split("/", 1)
            source, target = library(name) / inside, pathlib.Path(package.name, "vendor", target)
            wanted |= files_of(source, target) if source.is_dir() else {target: source}
        generator = package / "generate.py"
        if generator.is_file():
            # Prints {file name: text}: files made from the pinned libraries.
            done = subprocess.run([sys.executable, "-I", "-B", generator, *[library(n) for n in sorted(
                {s.split("/")[0] for s in VENDORED.get(package.name, {})})]], capture_output=True, text=True)
            if done.returncode:
                sys.exit(f"build: {generator.relative_to(ROOT)} failed:\n{done.stderr}")
            wanted |= {pathlib.Path(package.name, n): t.encode() for n, t in json.loads(done.stdout).items()}
    if window:
        ui = BUILD / "ui"
        done = subprocess.run(["sh", ROOT / "spikes" / "s2b-ui-patch" / "make-ui.sh", ui], capture_output=True, text=True)
        if done.returncode:
            sys.exit(f"build: make-ui.sh failed:\n{done.stdout}{done.stderr}")
        wanted |= files_of(ui / "pkg", pathlib.Path("pkg"))
        members.append("pkg/**")
    lock = SRC / "package.lock"
    if lock.is_file():
        wanted[pathlib.Path("package.lock")] = lock
    listed = ", ".join(f'"{m}"' for m in members)
    wanted[pathlib.Path("workspace.blood")] = f"Workspace {{\n    members: [{listed}]\n}}\n".encode()
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    mirror(wanted, WORKSPACE)


def blood(*arguments, **how):
    """Run blood in the workspace, with the project's own tools."""
    command = '. "$1"; cd "$2"; shift 2; exec blood "$@"'
    environment = dict(os.environ, BLOOD_PKG_CACHE=str(CACHE.parent / "blood-packages"))
    if os.environ.get("SYRINGE_BLOOD_REPO"):
        environment["BLOOD_PKG_OFFICIAL_REPO"] = os.environ["SYRINGE_BLOOD_REPO"]
    return subprocess.run(["sh", "-c", command, "sh", ROOT / ".tools" / "env.sh", WORKSPACE, *arguments],
                          env=environment, **how).returncode


def fetch_packages():
    """Make sure the packages of src/package.lock are in the cache. Nothing is downloaded if they are."""
    if not (SRC / "package.lock").is_file():
        return
    silent = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if blood("pkg", "fetch", "--offline", **silent) and blood("pkg", "fetch"):
        sys.exit("build: could not fetch the Blood packages of src/package.lock")


def package_name(folder):
    """The name a package is checked and built by, which need not be its folder's."""
    manifest = (SRC / folder / "package.blood").read_text()
    return re.search(r'Package \{\s*name: "([^"]+)"', manifest).group(1)


def main():
    command, *rest = sys.argv[1:] or ["help"]
    more = []
    if "--" in rest:
        rest, more = rest[:rest.index("--")], rest[rest.index("--") + 1:]
    if command == "assemble":
        assemble("--window" in rest)
        return 0
    if command not in ("check", "test", "build"):
        print(__doc__)
        return 0 if command in ("help", "-h", "--help") else 2
    for name in rest:
        if not (SRC / name).is_dir():
            sys.exit(f"build: there is no src/{name}")
    if command == "build":
        rest = rest or ["syringe"]
        assemble(WINDOW in rest)
        (BUILD / "bin").mkdir(exist_ok=True)
        fetch_packages()
        return max(blood("build", "--release", package_name(name), "-o", BUILD / "bin" / name) for name in rest)
    assemble(WINDOW in rest)
    if not rest:
        rest = sorted(p.parent.name for p in SRC.glob("*/package.blood") if p.parent.name != WINDOW)
        print(f"build: without {WINDOW}, which has to be named", file=sys.stderr)
    fetch_packages()
    if command == "test" and WINDOW in rest:
        (BUILD / "bin").mkdir(exist_ok=True)
        failed = blood("build", "--release", package_name("standin"), "-o", BUILD / "bin" / "standin")
        if failed:
            return failed
    return blood(command, *[package_name(name) for name in rest], *more)


if __name__ == "__main__":
    sys.exit(main())
