"""Where everything is, and the two things this tool downloads (deps.json): Csmith, which is built here, and
pycparser. Run it once before anything else: python3 tools/fuzz/setup_tools.py"""
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tarfile
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
STATE = ROOT / "build" / "fuzz"
TOOLS = ROOT / ".tools"
CLANG = pathlib.Path(os.environ.get("SYRINGE_CLANG", TOOLS / "cc"))
LLVM_BIN = next((TOOLS / "llvm" / "usr" / "lib" / "llvm").glob("*/bin"))
CSMITH = STATE / "csmith"
PINS = json.loads((HERE / "deps.json").read_text())


def library(name):
    """The unpacked source of a pinned download. One with the wrong hash is never unpacked."""
    pin = PINS[name]
    folder = STATE / "src" / f"{name}-{pin['sha256'][:16]}"
    if folder.is_dir():
        return folder
    archive = STATE / "dl" / f"{name}-{pin['sha256'][:16]}.tar.gz"
    if not archive.is_file():
        archive.parent.mkdir(parents=True, exist_ok=True)
        print(f"downloading {pin['url']}", file=sys.stderr)
        request = urllib.request.Request(pin["url"], headers={"User-Agent": "fetch"})
        with urllib.request.urlopen(request, timeout=60) as answer, open(archive, "wb") as f:
            shutil.copyfileobj(answer, f)
    got = hashlib.sha256(archive.read_bytes()).hexdigest()
    if got != pin["sha256"]:
        sys.exit(f"fuzz: {archive.name} has the wrong hash: expected {pin['sha256']}, got {got}")
    part = folder.with_name(folder.name + ".part")
    shutil.rmtree(part, ignore_errors=True)
    with tarfile.open(archive) as t:
        t.extractall(part, filter="data")
    [inner] = part.iterdir()
    inner.rename(folder)
    part.rmdir()
    return folder


def emulator():
    """The ARM64 emulator, from the pin of the judge (gate/deps.json), or nothing if it was not set up."""
    found = list((STATE / "qemu").rglob("qemu-aarch64"))
    return found[0] if found else None


def unpack_emulator():
    pin = json.loads((ROOT / "gate" / "deps.json").read_text())["qemu"]
    if emulator() is not None:
        return
    name = pin["url"].rsplit("/", 1)[1]
    archive = STATE / "dl" / name
    # What gate/fetch.py has downloaded already, here or in the tree that the tools come from.
    kept = [t / "gate" / "out" / "deps" / pin["sha256"][:16] / name for t in (ROOT, TOOLS.resolve().parent)]
    archive.parent.mkdir(parents=True, exist_ok=True)
    if not archive.is_file():
        if found := next((k for k in kept if k.is_file()), None):
            shutil.copyfile(found, archive)
        else:
            request = urllib.request.Request(pin["url"], headers={"User-Agent": "fetch"})
            with urllib.request.urlopen(request, timeout=60) as answer, open(archive, "wb") as f:
                shutil.copyfileobj(answer, f)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != pin["sha256"]:
        sys.exit(f"fuzz: {archive.name} has the wrong hash")
    with tarfile.open(archive) as t:
        t.extractall(STATE / "qemu", filter="data")


def build_csmith(jobs=3):
    if (CSMITH / "bin" / "csmith").is_file():
        return
    source = library("csmith")
    # Up to nine parameters instead of four, so that some arguments are passed on the stack.
    options = source / "src" / "CGOptions.h"
    text = options.read_text()
    old = "CGOPTIONS_DEFAULT_MAX_PARAMS\t\t(5)"
    if old in text:
        options.write_text(text.replace(old, "CGOPTIONS_DEFAULT_MAX_PARAMS\t\t(10)"))
    elif "CGOPTIONS_DEFAULT_MAX_PARAMS\t\t(10)" not in text:
        sys.exit("fuzz: this Csmith no longer sets its number of parameters where it did")
    work = STATE / "csmith-build"
    subprocess.run(["cmake", "-S", source, "-B", work, "-DCMAKE_BUILD_TYPE=Release",
                    "-DCMAKE_POLICY_VERSION_MINIMUM=3.5", f"-DCMAKE_INSTALL_PREFIX={CSMITH}"], check=True)
    subprocess.run(["cmake", "--build", work, "-j", str(jobs)], check=True)
    subprocess.run(["cmake", "--install", work], check=True)


sys.path.insert(0, str(library("pycparser")))
import pycparser.c_ast  # noqa: E402
import pycparser.c_generator  # noqa: E402
import pycparser.c_parser  # noqa: E402
import pycparser  # noqa: E402

if __name__ == "__main__":
    build_csmith()
    unpack_emulator()
