#!/usr/bin/env python3
"""Download the dependencies pinned in deps.json, check their hashes and unpack them.

usage: fetch.py DEST      -> DEST/dl/*, DEST/zydis, DEST/zycore, DEST/sqlite
An archive with the wrong hash is never unpacked. SYRINGE_MIRROR names a folder
with the archives, used instead of the network.
"""
import hashlib
import json
import os
import pathlib
import shutil
import sys
import tarfile
import urllib.request
import zipfile

HERE = pathlib.Path(__file__).resolve().parent


def main():
    dest = pathlib.Path(sys.argv[1]).resolve()
    deps = json.loads((HERE / "deps.json").read_text())
    (dest / "dl").mkdir(parents=True, exist_ok=True)
    for name, dep in deps.items():
        archive = dest / "dl" / (name + "-" + dep["url"].rsplit("/", 1)[1])
        if not archive.exists():
            part = archive.with_name(archive.name + ".part")
            mirror = os.environ.get("SYRINGE_MIRROR")
            if mirror:
                shutil.copyfile(pathlib.Path(mirror) / archive.name, part)
            else:
                print(f"downloading {dep['url']}")
                request = urllib.request.Request(dep["url"], headers={"User-Agent": "fetch"})
                with urllib.request.urlopen(request, timeout=60) as r, open(part, "wb") as f:
                    shutil.copyfileobj(r, f)
            part.replace(archive)
        with open(archive, "rb") as f:
            got = hashlib.file_digest(f, "sha256").hexdigest()
        if got != dep["sha256"]:
            sys.exit(f"fetch: {archive.name} has the wrong hash: expected {dep['sha256']}, got {got}")
        out = dest / name
        stamp = out / ".sha256"
        if stamp.exists() and stamp.read_text() == got:
            continue
        shutil.rmtree(out, ignore_errors=True)
        temp = dest / (name + ".part")
        shutil.rmtree(temp, ignore_errors=True)
        temp.mkdir()
        if archive.suffix == ".zip":
            with zipfile.ZipFile(archive) as z:
                z.extractall(temp)
        else:
            with tarfile.open(archive) as t:
                t.extractall(temp, filter="data")
        inner = list(temp.iterdir())
        if len(inner) != 1:
            sys.exit(f"fetch: {archive.name} does not hold exactly one folder")
        inner[0].rename(out)
        temp.rmdir()
        stamp.write_text(got)
        print(f"{name} {dep['version']} unpacked")


if __name__ == "__main__":
    main()
