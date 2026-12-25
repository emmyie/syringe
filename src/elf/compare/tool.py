"""Build one of the two tools of this folder in a workspace of its own, out of core, elf and the tool."""
import os
import pathlib
import shutil
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ELF = HERE.parent
ROOT = ELF.parent.parent


def build(name, work):
    """The path of the release program made from NAME.blood.in, built in the folder work."""
    work = pathlib.Path(work).resolve()
    ws = work / f"ws-{name}"
    shutil.rmtree(ws, ignore_errors=True)
    for package in ("core", "elf"):
        (ws / package).mkdir(parents=True)
        for file in (ROOT / "src" / package).glob("*.blood"):
            if not file.name.endswith("_tests.blood"):
                shutil.copy(file, ws / package / file.name)
    tool = ws / name
    tool.mkdir()
    shutil.copy(HERE / f"{name}.blood.in", tool / f"{name}.blood")
    (tool / "package.blood").write_text(
        f'Package {{\n    name: "{name}"\n    src: "."\n    entry: "{name}.main"\n'
        '    deps: [Dep { name: "core" }, Dep { name: "elf" }]\n    ffi: Ffi {}\n}\n')
    (ws / "workspace.blood").write_text(f'Workspace {{\n    members: ["core", "elf", "{name}"]\n}}\n')
    out = work / name
    command = '. "$1"; cd "$2"; blood check && exec blood build --release "$3" -o "$4"'
    done = subprocess.run(["sh", "-c", command, "sh", ROOT / ".tools" / "env.sh", ws, name, out],
                          capture_output=True, text=True)
    if done.returncode:
        sys.exit(f"building {name} failed:\n{done.stdout}{done.stderr}")
    return out
