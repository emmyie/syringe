#!/usr/bin/env python3
"""Download the pinned files into out/dl, check their hashes, unpack to out/deps.

deps.json holds the tools, which are kept up to date. corpus.json holds the programs that are
measured. Those stay at one version on purpose, so that results of different days can be compared.

Usage: fetch.py [NAME ...]   (no names: all of them)
SYRINGE_MIRROR: folder with the downloaded files, used instead of the network.
"""
import hashlib, json, os, pathlib, shutil, sys, tarfile, urllib.parse, urllib.request, zipfile

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE / "out"
DEPS = json.loads((HERE / "deps.json").read_text())
DEPS.update((p["name"], p) for p in json.loads((HERE / "corpus.json").read_text())["programs"])


def file_name(name):
    base = urllib.parse.unquote(DEPS[name]["url"].rsplit("/", 1)[1])
    # Tag archives are all called TAG.tar.gz, so they are stored under the dependency's name.
    return f"{name}.tar.gz" if "/archive/refs/tags/" in DEPS[name]["url"] else base


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def download(name):
    dep, path = DEPS[name], OUT / "dl" / file_name(name)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + ".part")
        mirror = os.environ.get("SYRINGE_MIRROR")
        if mirror:
            shutil.copyfile(pathlib.Path(mirror) / path.name, part)
        else:
            print(f"downloading {dep['url']}", file=sys.stderr)
            with urllib.request.urlopen(dep["url"], timeout=120) as r, open(part, "wb") as f:
                shutil.copyfileobj(r, f)
        part.replace(path)
    got = sha256(path)
    if got != dep["sha256"]:
        sys.exit(f"fetch: {path.name} has the wrong hash\n  expected {dep['sha256']}\n  got      {got}")
    return path


def fetch(name):
    """Return the unpacked folder. The stamp holds the hash, so a changed pin unpacks again."""
    dest = OUT / "deps" / name
    stamp = OUT / "deps" / f"{name}.sha256"
    if dest.is_dir() and stamp.exists() and stamp.read_text() == DEPS[name]["sha256"]:
        return dest
    archive = download(name)
    temp = OUT / "deps" / f"{name}.part"
    for old in (temp, dest):
        shutil.rmtree(old, ignore_errors=True)
    temp.mkdir(parents=True)
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as z:
            for info in z.infolist():
                target = z.extract(info, temp)  # refuses paths that leave temp
                if (info.external_attr >> 16) & 0o111 and not info.is_dir():
                    os.chmod(target, 0o755)
    else:
        with tarfile.open(archive) as t:
            t.extractall(temp, filter="data")
    inner = list(temp.iterdir())
    if len(inner) == 1 and inner[0].is_dir():
        inner[0].rename(dest)
        temp.rmdir()
    else:
        temp.rename(dest)
    stamp.write_text(DEPS[name]["sha256"])
    return dest


if __name__ == "__main__":
    for n in sys.argv[1:] or DEPS:
        fetch(n)
        print(f"ok {n} {DEPS[n]['version']}")
