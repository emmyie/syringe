#!/usr/bin/env python3
"""Download the pinned tools into .tools/, check their hashes, and write .tools/env.sh.

Environment:
  SYRINGE_CLANG   Clang to use (19 or newer). Otherwise one is searched for.
  SYRINGE_MIRROR  Folder with the archives, used instead of the network.
"""
import hashlib
import os
import pathlib
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOOLS = ROOT / ".tools"
MIN_CLANG = 19

BLOOD_VERSION = "0.0.23"
BLOOD_IDENTITY = "blood 0.0.23 (#304e45c1"

ARCHIVES = {
    "blood": {
        "file": "blood-0.0.23-linux-x86_64.tar.gz",
        "url": "https://github.com/anomalyco/blood/releases/download/v0.0.23/blood-0.0.23-linux-x86_64.tar.gz",
        "sha256": "22bc7b4896607dfc0d69dab91db54416b94367b81646e77d12054f682866ec9a",
        "into": "blood-0.0.23",
    },
    "wgpu-native": {
        "file": "wgpu-linux-x86_64-release.zip",
        "url": "https://github.com/gfx-rs/wgpu-native/releases/download/v29.0.1.1/wgpu-linux-x86_64-release.zip",
        "sha256": "95a4d90c071005a98d03eab348beaa6b07e16eb00d1dcdb9f8348f75eb97ec5a",
        "into": "wgpu-native-29.0.1.1",
    },
}


def fail(message):
    sys.exit(f"setup: {message}")


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fetch(item):
    """Return the archive's path. An archive with the wrong hash is never unpacked."""
    path = TOOLS / "dl" / item["file"]
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + ".part")
        mirror = os.environ.get("SYRINGE_MIRROR")
        if mirror:
            shutil.copyfile(pathlib.Path(mirror) / item["file"], part)
        else:
            print(f"downloading {item['url']}")
            with urllib.request.urlopen(item["url"], timeout=60) as r, open(part, "wb") as f:
                shutil.copyfileobj(r, f)
        part.replace(path)
    got = sha256(path)
    if got != item["sha256"]:
        fail(f"{path.name} has the wrong hash\n  expected {item['sha256']}\n  got      {got}\n"
             f"Delete {path} and try again. If it happens twice, do not use the file.")
    return path


def unpack(archive, into):
    """Unpack once. A half-finished folder is never left under the final name."""
    dest = TOOLS / into
    if dest.exists():
        return dest
    temp = TOOLS / (into + ".part")
    shutil.rmtree(temp, ignore_errors=True)
    temp.mkdir(parents=True)
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as z:
            z.extractall(temp)
    else:
        with tarfile.open(archive) as t:
            t.extractall(temp, filter="data")
    inner = list(temp.iterdir())
    if len(inner) == 1 and inner[0].is_dir():
        inner[0].rename(dest)
        temp.rmdir()
    else:
        temp.rename(dest)
    return dest


def clang_version(path):
    try:
        out = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=20).stdout
    except OSError:
        return 0
    found = re.search(r"clang version (\d+)", out)
    return int(found.group(1)) if found else 0


def find_clang():
    chosen = os.environ.get("SYRINGE_CLANG")
    names = [chosen] if chosen else [
        *(f"clang-{v}" for v in range(23, MIN_CLANG - 1, -1)), "clang",
        *(f"/usr/lib/llvm/{v}/bin/clang" for v in range(23, MIN_CLANG - 1, -1)),
        *sorted(map(str, TOOLS.glob("llvm/usr/lib/llvm/*/bin/clang"))),
    ]
    for name in names:
        path = shutil.which(name)
        if path and clang_version(path) >= MIN_CLANG:
            return path
    fail(f"Clang {MIN_CLANG} or newer was not found. Install it, or set SYRINGE_CLANG.")


def main():
    if sys.version_info < (3, 12):
        fail("Python 3.12 or newer is needed")
    if sys.platform != "linux" or os.uname().machine != "x86_64":
        fail("only x86-64 Linux is supported for now")

    where = {name: unpack(fetch(item), item["into"]) for name, item in ARCHIVES.items()}
    blood, wgpu = where["blood"], where["wgpu-native"]
    clang = find_clang()

    cc = TOOLS / "cc"
    cc.write_text("#!/bin/sh\n" + " ".join([
        "exec", shlex.quote(clang), "-DUI_LINUX_HAS_WGPU=1",
        shlex.quote(f"-I{wgpu}/include"), shlex.quote(f"-L{wgpu}/lib"),
        shlex.quote(f"-Wl,-rpath,{wgpu}/lib"), '"$@"']) + "\n")
    cc.chmod(0o755)

    cache = pathlib.Path(os.environ.get("XDG_CACHE_HOME") or pathlib.Path.home() / ".cache")
    env = {
        "BLOOD_CC": str(cc),
        # Blood refuses a cache inside the checkout.
        "BLOOD_CACHE_DIR": str(cache / "syringe" / "blood"),
        "BLOOD_TOOLCHAIN": "local",
    }
    (TOOLS / "env.sh").write_text(
        "# Written by tools/setup.py. Use it with: . .tools/env.sh\n"
        + f"export PATH={shlex.quote(str(blood))}:\"$PATH\"\n"
        + "".join(f"export {k}={shlex.quote(v)}\n" for k, v in env.items()))

    got = subprocess.run([blood / "blood", "--version"], capture_output=True, text=True,
                         env={**os.environ, **env}).stdout.strip()
    if not got.startswith(BLOOD_IDENTITY):
        fail(f"unexpected compiler: {got!r}")
    print(f"ready: {got}\nclang: {clang} (version {clang_version(clang)})\nnow run: . .tools/env.sh")


main()
