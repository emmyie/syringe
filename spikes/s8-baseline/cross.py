#!/usr/bin/env python3
"""Build cross/hello.c for x86-64 Linux, ARM64 Linux and x86-64 Windows, run all, compare.

ARM64 runs under qemu-user inside the tool image. Windows programs run under the installed Wine,
with a new prefix in a temporary folder.
"""
import os, pathlib, shutil, subprocess, sys, tempfile

import container

HERE = pathlib.Path(__file__).resolve().parent
EXPECTED_LINES = 3
BUILDS = {
    "x86_64-gcc": "gcc -O2",
    "x86_64-clang": "clang-19 -O2",
    "aarch64-gcc": "aarch64-linux-gnu-gcc -O2",
    "aarch64-clang": "clang-19 --target=aarch64-linux-gnu -O2",
    "windows-gcc.exe": "x86_64-w64-mingw32-gcc -O2 -D__USE_MINGW_ANSI_STDIO=1",
    "windows-clang.exe": "clang-19 --target=x86_64-w64-mingw32 -O2 -D__USE_MINGW_ANSI_STDIO=1",
}


def wine_env(tmp):
    """Nothing of the user's own Wine is used: new prefix, new home, no menus, no windows."""
    (tmp / "home").mkdir()
    return {"PATH": "/usr/bin:/bin", "HOME": str(tmp / "home"), "WINEPREFIX": str(tmp / "prefix"),
            "WINEDEBUG": "-all", "WINEDLLOVERRIDES": "mscoree,mshtml=;winemenubuilder.exe=d",
            "XDG_CONFIG_HOME": str(tmp / "home/config"), "XDG_CACHE_HOME": str(tmp / "home/cache"),
            "XDG_DATA_HOME": str(tmp / "home/data"), "XDG_RUNTIME_DIR": str(tmp / "home")}


def run_all(sources, tmp):
    """Return one {build: output} per source. One container and one Wine prefix serve them all.

    Raises RuntimeError on any build or run failure.
    """
    script = "set -e\n"
    names = []
    for i, source in enumerate(sources):
        (tmp / str(i)).mkdir()
        shutil.copyfile(source, tmp / str(i) / "hello.c")
        script += f"cd /work/{i}\n"
        script += "".join(f"{cc} -o {name} hello.c\n" for name, cc in BUILDS.items())
        for name in BUILDS:
            if name.startswith("x86_64"):
                script += f"./{name} > {name}.out\n"
            elif name.startswith("aarch64"):
                script += f"qemu-aarch64 -L /usr/aarch64-linux-gnu ./{name} > {name}.out\n"
    r = container.run(["sh", "-c", script], [(tmp, "/work", "rw")], timeout=300)
    if r.returncode != 0:
        raise RuntimeError(f"container: {r.stderr[-2000:]}")
    env = wine_env(tmp)
    try:
        for i in range(len(sources)):
            out = {n: (tmp / str(i) / f"{n}.out").read_text() for n in BUILDS if not n.endswith(".exe")}
            for name in BUILDS:
                if name.endswith(".exe"):
                    w = subprocess.run(["wine", str(tmp / str(i) / name)], env=env, cwd=tmp,
                                       capture_output=True, timeout=240)
                    if w.returncode != 0:
                        raise RuntimeError(f"wine {name}: exit {w.returncode} {w.stderr[-1000:]!r}")
                    # Windows programs write CR LF in text mode. That is the only difference allowed.
                    out[name] = w.stdout.decode().replace("\r\n", "\n")
            names.append(out)
    finally:
        # Ends only the Wine server of this prefix.
        subprocess.run(["wineserver", "-k"], env=env, capture_output=True, timeout=60)
        subprocess.run(["wineserver", "-w"], env=env, capture_output=True, timeout=60)
    return names


def differences(outputs):
    want = outputs["x86_64-gcc"]
    if len(want.splitlines()) != EXPECTED_LINES:
        return [f"x86_64-gcc printed {len(want.splitlines())} lines, not {EXPECTED_LINES}"]
    return [f"{n}: {o!r} instead of {want!r}" for n, o in outputs.items() if o != want]


def report(outputs):
    bad = differences(outputs)
    for line in bad:
        print(f"DIFFERENT {line}")
    if not bad:
        print(f"same output from {len(outputs)} builds: {', '.join(outputs)}")
        print(outputs["x86_64-gcc"], end="")
    return bad


def main():
    """cross.py [FILE.c]   compare one program's output across the builds
    cross.py --check    hello.c must agree, and a copy that depends on the target must not"""
    hello = HERE / "cross" / "hello.c"
    with tempfile.TemporaryDirectory(prefix="s8-cross-") as d:
        d = pathlib.Path(d)
        if sys.argv[1:] != ["--check"]:
            source = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else hello
            sys.exit(1 if report(run_all([source], d)[0]) else 0)
        text = hello.read_text()
        planted = text.replace("(int)sizeof(void *)", "(int)sizeof(long)")
        assert planted != text, "the fault could not be planted"
        (d / "differs.c").write_text(planted)
        good, bad = run_all([hello, d / "differs.c"], d)
    if report(good):
        sys.exit(1)
    caught = sorted(line.split(":")[0] for line in differences(bad))
    if caught != ["windows-clang.exe", "windows-gcc.exe"]:
        sys.exit(f"FAIL: the planted difference was reported for {caught}, not for the two Windows builds")
    print("caught: long has another size on Windows")


if __name__ == "__main__":
    main()
