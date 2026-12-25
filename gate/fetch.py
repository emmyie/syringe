#!/usr/bin/env python3
"""Download what gate/deps.json pins into gate/out/deps/ and check the hashes. The judge itself never goes to
the network: run this once, and again after a pin changes.

SYRINGE_MIRROR: a folder with the files, as VERSION/FILE, used instead of the network.
"""
import sys

if not sys.flags.isolated:
    import os
    os.execv(sys.executable, [sys.executable, "-I", "-B", os.path.abspath(__file__), *sys.argv[1:]])

import json
import os
import pathlib
import shutil
import urllib.request

GATE = pathlib.Path(__file__).resolve().parent
sys.path.append(str(GATE))
sys.dont_write_bytecode = True
sys.pycache_prefix = "/dev/null/none"

from judge import arm64, common  # noqa: E402


def main():
    for name, item in json.loads((GATE / "deps.json").read_text()).items():
        path = arm64.archive_path(item)
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            part = path.with_name(path.name + ".part")
            mirror = os.environ.get("SYRINGE_MIRROR")
            if mirror:
                shutil.copyfile(pathlib.Path(mirror) / item["version"] / path.name, part)
            else:
                print(f"downloading {item['url']}")
                with urllib.request.urlopen(item["url"], timeout=120) as response, open(part, "wb") as f:
                    shutil.copyfileobj(response, f)
            part.replace(path)
        got = common.sha256_file(path)
        if got != item["sha256"]:
            sys.exit(f"fetch: {path.name} has the wrong hash\n  expected {item['sha256']}\n  got      {got}\n"
                     f"Delete {path} and try again. If it happens twice, do not use the file.")
        print(f"ok {name} {item['version']}")


if __name__ == "__main__":
    main()
