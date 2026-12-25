#!/usr/bin/env python3
"""Does Ghidra do badly only because of our compiler flags? Build some programs the way many
distributions do (entry markers) and at fixed addresses, and score those too.

Usage: flags.py WORKDIR [PROGRAM ...]
"""
import sys

import baseline, build

build.CORPUS["configs"] = {
    "gcc-O2": "gcc -O2",
    "gcc-O2-markers": "gcc -O2 -fcf-protection=full",
    "gcc-O2-fixed": "gcc -O2 -fno-pie -no-pie",
}

if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    result = baseline.measure(sys.argv[1], sys.argv[2:] or ["cjson", "zlib", "argon2", "md4c"], jobs=4,
                              prototype_configs=())
    print(baseline.table(result))
    sys.exit(any("failed" in r for r in result["rows"]))
