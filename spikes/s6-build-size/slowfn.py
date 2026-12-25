#!/usr/bin/env python3
"""A program that is one function, for timing how the release build grows with it.

    slowfn.py OUT BLOCKS

Each block is a few lines: a number, a short loop that pushes to a list, and a
condition. Dev builds stay near one second; release builds do not. Run it through
check.sh, or build OUT by hand with `blood build --release app.main`.
"""

import sys
from pathlib import Path


def write(out, blocks):
    body = [
        "pub fn big(x: u64) -> u64 {",
        "    let acc: u64 = x",
        "    let list: Vec<u64> = []",
    ]
    for b in range(blocks):
        body.append(f"""    let v{b} = acc.wrapping_mul({b + 3}u64) >> 3u64
    for i in 0u64..v{b} % 4u64 + 1u64 {{
        list.push(v{b})
        if (v{b} ^ i) % 3u64 == 0u64 {{ acc ^= i }}
    }}
    acc = acc.wrapping_add(v{b})""")
    body += ["    acc.wrapping_add(list.len())", "}"]
    main = """pub fn main() needs { std.sys.Stdio } fails { std.sys.IoError } {
    let r = big(9u64)
    std.sys.Stdio.write_out("$r\\n")?
}"""
    out.mkdir(parents=True, exist_ok=True)
    (out / "main.blood").write_text("namespace app\n\n" + "\n".join(body) + "\n\n" + main + "\n")
    (out / "package.blood").write_text('Package {\n    name: "app"\n    entry: "app.main"\n}\n')


if __name__ == "__main__":
    write(Path(sys.argv[1]), int(sys.argv[2]))
