#!/usr/bin/env python3
"""Hold the declarations of src/core/library.blood against the headers of this PC, with the C compiler.

For every function with a header: the header declares it, our declaration may stand next to the header's (types,
"..." and const as far as C counts them), and the compiler knows it as never returning exactly if we do. Functions without a header are those that
only compilers call; nothing here can check them, and their number is printed.

Run from anywhere: python3 src/core/tests/library_against_headers.py
"""

import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TABLE = os.path.join(HERE, "..", "library.blood")

# Known to the compiler or the headers in a way that says nothing about our list.
NOT_MARKED_BY_HEADERS = set()


def split_parameters(text):
    parts, depth, start = [], 0, 0
    for i, c in enumerate(text):
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
        elif c == "," and depth == 0:
            parts.append(text[start:i].strip())
            start = i + 1
    parts.append(text[start:].strip())
    return [p for p in parts if p and p != "void"]


def declarations():
    source = open(TABLE).read()
    table = source[source.index('r#"') + 3 : source.rindex('"#')]
    header = ""
    for line in table.split("\n"):
        if not line:
            continue
        if line.startswith("#"):
            header = line[1:]
            continue
        stops = line.startswith("noreturn ")
        if stops:
            line = line[len("noreturn ") :]
        depth = 0
        for open_at in range(len(line) - 1, -1, -1):
            depth += {")": 1, "(": -1}.get(line[open_at], 0)
            if depth == 0:
                break
        name = re.search(r"[A-Za-z0-9_]+$", line[:open_at]).group(0)
        result = line[: open_at - len(name)].strip()
        yield header, name, result, split_parameters(line[open_at + 1 : -1]), stops


def compile_c(lines, defines, extra):
    """The numbers of the lines that the compiler complains about, and what it says."""
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "check.c")
        with open(path, "w") as out:
            out.write("\n".join(lines) + "\n")
        run = subprocess.run(
            ["gcc", "-std=gnu2x", "-fmax-errors=0"]
            # The warning about reaching the end needs more than a look at the syntax.
            + (["-c", "-o", os.devnull, "-Wreturn-type"] if extra else ["-fsyntax-only", "-w"])
            + [f"-D{d}" for d in defines]
            + [path],
            capture_output=True,
            text=True,
            env={**os.environ, "LC_ALL": "C"},
        )
    kind = "warning" if extra else "error"
    found = {}
    for message in run.stderr.split("\n"):
        at = re.match(rf".*check\.c:(\d+):\d+: {kind}: (.*)", message)
        if at:
            found.setdefault(int(at.group(1)), at.group(2))
    if run.returncode != 0 and not found:
        sys.exit("the compiler failed:\n" + run.stderr)
    return found


def preamble(headers):
    return ["#include <stddef.h>", "#include <stdint.h>", "#include <stdarg.h>", "#include <sys/types.h>",
            "#include <stdio.h>"] + [f"#include <{h}>" for h in headers]


def check_types(entries, headers, defines):
    """Those whose type does not agree, with what the compiler says."""
    lines = preamble(headers)
    at = {}
    for number, (header, name, result, params, stops, variadic) in enumerate(entries):
        listed = ", ".join(params + (["..."] if variadic else [])) or "void"
        # The first line fails if no header declares it, the second if ours conflicts with theirs.
        lines.append(f"static __typeof__(&{name}) declared{number};")
        at[len(lines)] = name
        lines.append(f"{result} ({name})({listed});")
        at[len(lines)] = name
    found = compile_c(lines, defines, False)
    stray = [m for n, m in found.items() if n not in at]
    if stray:
        sys.exit("errors outside the checks: " + "; ".join(stray[:5]))
    out = {}
    for n, m in sorted(found.items()):
        out.setdefault(at[n], m)
    return out


def check_stops(entries, headers):
    """Call each one at the end of a function that returns a number: the compiler warns where the call comes back."""
    lines = preamble(headers)
    at = {}
    for number, (header, name, result, params, stops, variadic) in enumerate(entries):
        lines += [f"static __typeof__({p}) a{number}_{k};" for k, p in enumerate(params)]
        passed = ", ".join(f"a{number}_{k}" for k in range(len(params)))
        lines.append(f"int t{number}(void) {{ {name}({passed}); }}")
        at[len(lines)] = (name, stops)
    warned = compile_c(lines, ["_GNU_SOURCE"], True)
    wrong = []
    for line, (name, stops) in at.items():
        comes_back = line in warned
        if comes_back == stops and name not in NOT_MARKED_BY_HEADERS:
            wrong.append(f"{name}: we say {'never returns' if stops else 'returns'}, the header does not")
    return wrong


def main():
    entries = []
    unchecked = []
    for header, name, result, params, stops in declarations():
        variadic = bool(params) and params[-1] == "..."
        if variadic:
            params = params[:-1]
        if header:
            entries.append((header, name, result, params, stops, variadic))
        else:
            unchecked.append(name)
    headers = sorted({e[0] for e in entries})

    wrong = check_types(entries, headers, ["_GNU_SOURCE"])
    # Some have other parameter types for programs that ask for the GNU extensions (enums for int).
    plain = []
    if wrong:
        again = [e for e in entries if e[1] in wrong]
        still = check_types(again, headers, ["_DEFAULT_SOURCE"])
        plain = sorted(n for n in wrong if n not in still)
        wrong = {n: m for n, m in wrong.items() if n in still}
    problems = [f"{name}: {message}" for name, message in sorted(wrong.items())]
    if not problems:
        problems = check_stops(entries, headers)
    for p in problems:
        print(p)
    print(f"{len(entries)} functions held against {len(headers)} headers, {len(unchecked)} have none")
    if plain:
        print("agree only without _GNU_SOURCE:", " ".join(plain))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
