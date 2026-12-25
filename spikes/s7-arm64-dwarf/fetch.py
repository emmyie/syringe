#!/usr/bin/env python3
"""Download what deps.json and corpus.json pin into out/, check the hashes, and unpack.

S7_MIRROR: a folder with already downloaded files, used instead of the network.
"""
import hashlib, io, json, lzma, os, pathlib, shutil, subprocess, sys, tarfile, urllib.request

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE / "out"
DL = OUT / "dl"
LLVM_TOOLS = ["llvm-mc", "llvm-dwarfdump", "llvm-objcopy", "llvm-objdump", "llvm-dwp", "llvm-symbolizer", "clang", "clang-23", "lld", "ld.lld"]


def fetch(name, item):
    path = DL / (name + "--" + item["url"].rsplit("/", 1)[1])
    if not path.exists():
        DL.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + ".part")
        mirror = os.environ.get("S7_MIRROR")
        if mirror and (pathlib.Path(mirror) / path.name).exists():
            shutil.copyfile(pathlib.Path(mirror) / path.name, part)
        else:
            print(f"downloading {name}", flush=True)
            req = urllib.request.Request(item["url"], headers={"User-Agent": "fetch/1"})
            with urllib.request.urlopen(req, timeout=120) as r, open(part, "wb") as f:
                shutil.copyfileobj(r, f)
        part.replace(path)
    stamp = path.with_name(path.name + ".ok")
    if not stamp.exists() or stamp.read_text() != item["sha256"]:
        with open(path, "rb") as f:
            got = hashlib.file_digest(f, "sha256").hexdigest()
        if got != item["sha256"]:
            sys.exit(f"fetch: {path.name} has the wrong hash\n  want {item['sha256']}\n  got  {got}")
        stamp.write_text(item["sha256"])
    return path


def fresh(dest, make):
    """Run make(tmp) once; a half-made folder never gets the final name."""
    if dest.exists():
        return
    tmp = dest.with_name(dest.name + ".part")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    make(tmp)
    tmp.rename(dest)


def untar(archive, tmp, strip):
    with tarfile.open(archive) as t:
        members = []
        for m in t.getmembers():
            parts = pathlib.PurePosixPath(m.name).parts[strip:]
            if parts:
                m.name = "/".join(parts)
                members.append(m)
        t.extractall(tmp, members=members, filter="data")


def undeb(deb, tmp):
    data = deb.read_bytes()
    assert data[:8] == b"!<arch>\n", deb
    at = 8
    while at + 60 <= len(data):
        name = data[at:at + 16].decode().strip().rstrip("/")
        size = int(data[at + 48:at + 58])
        body = data[at + 60:at + 60 + size]
        if name.startswith("data.tar"):
            with tarfile.open(fileobj=io.BytesIO(body)) as t:
                # Debian's absolute symlinks point outside the folder; we do not need them.
                t.extractall(tmp, members=[m for m in t.getmembers()
                                        if m.isfile() or m.issym() and not m.linkname.startswith("/")], filter="data")
        at += 60 + size + (size & 1)


def llvm(archive, tmp):
    zstd = subprocess.Popen(["zstd", "-dc", "--long=30", str(archive)], stdout=subprocess.PIPE)
    wanted = [f"*/bin/{t}" for t in LLVM_TOOLS] + ["*/lib/clang/*"]
    subprocess.run(["tar", "-xf", "-", "-C", str(tmp), "--strip-components=1", "--wildcards", *wanted],
                   stdin=zstd.stdout, check=True)
    if zstd.wait() != 0:
        sys.exit("fetch: zstd failed")


def main():
    deps = json.loads((HERE / "deps.json").read_text())
    corpus = json.loads((HERE / "corpus.json").read_text())
    src = OUT / "src"
    for name in ("exarmo", "libdwarf"):
        archive = fetch(name, deps[name])
        fresh(src / name, lambda tmp: untar(archive, tmp, 1))
    archive = fetch("llvm", deps["llvm"])
    fresh(OUT / "llvm", lambda tmp: llvm(archive, tmp))
    for name, item in corpus.items():
        archive = fetch(name, item)
        if name == "aarchmrs":
            fresh(OUT / "corpus" / name, lambda tmp: untar(archive, tmp, 0))
        else:
            fresh(OUT / "corpus" / name, lambda tmp: undeb(archive, tmp))


if __name__ == "__main__":
    main()
