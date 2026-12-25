#!/usr/bin/env python3
"""Hold the declarations of src/core/library.blood against the headers of this PC, with the C compiler.

For every function with a header: the header declares it, our declaration may stand next to the header's (types,
"..." and const as far as C counts them), and the compiler knows it as never returning exactly if we do. Functions
without a header are those that only compilers call. Some of them are declared by the headers of a program built with
_FORTIFY_SOURCE, or are known to gcc itself: those are held against that. Nothing here can check the rest. Each of them
is in NO_HEADER with the place its declaration was taken from, and a new one without such a place fails.

For every name with 64 in it that some header declares (the functions of _Float64 aside) and whose plain name we know: the plain name is in LARGE_FILE,
and our declaration of it, with the structures for large files put in, may stand next to the header's declaration of
the other name. The structures are of the same size.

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


# What the headers call by another name for the functions with 64 in theirs.
FOR_LARGE_FILES = {
    "struct stat": "struct stat64", "struct statfs": "struct statfs64", "struct statvfs": "struct statvfs64",
    "struct rlimit": "struct rlimit64", "struct dirent": "struct dirent64", "off_t": "off64_t", "fpos_t": "fpos64_t",
    "glob_t": "glob64_t", "FTS": "FTS64", "FTSENT": "FTSENT64",
}
# Headers without a function of ours that may declare one with 64.
MORE_HEADERS = ["aio.h"]


def large_file_names():
    source = open(TABLE).read()
    rows = re.search(r"const LARGE_FILE: \[str; (\d+)\] = \[(.*?)\n\]", source, re.S)
    names = re.findall(r'"(\w+)"', rows.group(2))
    assert len(names) == int(rows.group(1))
    return names


def plain_name(name):
    """As core.library finds the plain function of a name with 64 in it."""
    irregular = {"preadv64v2": "preadv2", "pwritev64v2": "pwritev2"}
    return irregular.get(name, name.replace("64", "", 1))


def declared_names(headers):
    """Every function that one of the headers declares, as the compiler lists them, without those of _Float64."""
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "all.c")
        listing = os.path.join(folder, "all.txt")
        with open(path, "w") as out:
            out.write("\n".join(preamble(headers)) + "\n")
        subprocess.run(
            ["gcc", "-std=gnu2x", "-D_GNU_SOURCE", "-w", "-c", "-o", os.devnull, "-aux-info", listing, path],
            check=True,
        )
        with open(listing) as text:
            lines = [line for line in text if "_Float64" not in line]
        return {m.group(1) for line in lines if (m := re.search(r"\*/ extern [^(]*?\b(\w+) \(", line))}


def large(c_type):
    for plain, other in FOR_LARGE_FILES.items():
        c_type = re.sub(rf"\b{plain}\b", other, c_type)
    return c_type


def check_large_files(table, headers):
    """What is wrong with the names with 64, how many were held against a header and which none declares."""
    listed = large_file_names()
    problems = [f"{n}: in LARGE_FILE, and no declaration of it" for n in listed if n not in table]
    others = {}
    for name in sorted(declared_names(headers + MORE_HEADERS)):
        plain = plain_name(name)
        if "64" not in name or plain == name or name in table or plain not in table:
            continue
        if plain not in listed:
            problems.append(f"{name}: a header declares it and {plain} is not in LARGE_FILE")
        else:
            others[name] = table[plain]
    lines = preamble(headers + MORE_HEADERS)
    lines += [
        f'_Static_assert(sizeof({plain}) == sizeof({other}), "sizes");'
        for plain, other in FOR_LARGE_FILES.items()
    ]
    at = {len(preamble(headers + MORE_HEADERS)) + k + 1: p for k, p in enumerate(FOR_LARGE_FILES)}
    for name, (header, _, result, params, stops, variadic) in others.items():
        listed_types = ", ".join([large(p) for p in params] + (["..."] if variadic else [])) or "void"
        lines.append(f"{large(result)} ({name})({listed_types});")
        at[len(lines)] = name
    found = compile_c(lines, ["_GNU_SOURCE"], False)
    stray = [m for n, m in found.items() if n not in at]
    if stray:
        sys.exit("errors outside the checks: " + "; ".join(stray[:5]))
    # As with the plain names, some are declared with other types without the GNU extensions.
    failed = [at[n] for n in found]
    if failed:
        again = compile_c(lines, ["_DEFAULT_SOURCE", "_LARGEFILE64_SOURCE"], False)
        failed = [(at[n], found[n]) for n in found if n in again]
        problems += [f"{name}: {message}" for name, message in failed]
    declared = {plain_name(n) for n in others}
    # Only a function that no header declares at all may lack a header for its name with 64.
    undeclared = [n for n in listed if n not in declared and n in table]
    problems += [f"{n}: in LARGE_FILE, and no header declares it with 64" for n in undeclared if table[n][0]]
    return problems, len(others), undeclared


def compile_c(lines, defines, extra, flags=None):
    """The numbers of the lines that the compiler complains about, and what it says."""
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "check.c")
        with open(path, "w") as out:
            out.write("\n".join(lines) + "\n")
        run = subprocess.run(
            ["gcc", "-std=gnu2x", "-fmax-errors=0"]
            # The warning about reaching the end needs more than a look at the syntax.
            + (flags or (["-c", "-o", os.devnull, "-Wreturn-type"] if extra else ["-fsyntax-only", "-w"]))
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
            # string.h leaves out its basename once libgen.h has been seen.
            "#include <stdio.h>", "#include <string.h>"] + [f"#include <{h}>" for h in headers] + [
            # libgen.h makes this word stand for the other function of that name, __xpg_basename.
            "#undef basename"]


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


# Neither a header nor gcc has these, so each says where its declaration comes from. "glibc FILE" is that file of the
# GNU C library 2.41 (sourceware.org/git/glibc.git). "Itanium ABI" is the C++ ABI at itanium-cxx-abi.github.io/cxx-abi,
# with its part on exceptions, abi-eh.html. "LSB" is the Linux Standard Base Core Specification 5.0.
NO_HEADER = {
    "__stack_chk_fail": "glibc debug/stack_chk_fail.c",
    "__chk_fail": "glibc debug/chk_fail.c",
    "__fortify_fail": "glibc debug/fortify_fail.c",
    "__longjmp_chk": "glibc include/setjmp.h",
    "__gets_chk": "glibc debug/gets_chk.c",
    "__xpg_strerror_r": "glibc string/xpg-strerror.c",
    # It returns int there, and never returns: with nothing to hand back, we say void.
    "__libc_start_main": "LSB, __libc_start_main; glibc csu/libc-start.c",
    "__cxa_throw": "Itanium ABI, abi-eh.html",
    "__cxa_rethrow": "Itanium ABI, abi-eh.html",
    "__cxa_bad_cast": "Itanium ABI, abi-eh.html",
    "__cxa_bad_typeid": "Itanium ABI, abi-eh.html",
    "_Unwind_Resume": "Itanium ABI, abi-eh.html",
    "__cxa_atexit": "Itanium ABI, abi.html; glibc stdlib/cxa_atexit.c",
    "__cxa_finalize": "Itanium ABI, abi.html; glibc stdlib/cxa_finalize.c",
    "__cxa_thread_atexit_impl": "glibc stdlib/cxa_thread_atexit_impl.c",
    "__gmon_start__": "glibc csu/gmon-start.c",
    "__xstat": "glibc sysdeps/unix/sysv/linux/xstat64.c, where it is another name of __xstat64 on x86-64",
    "__fxstat": "glibc sysdeps/unix/sysv/linux/fxstat64.c, where it is another name of __fxstat64 on x86-64",
    "__lxstat": "glibc sysdeps/unix/sysv/linux/lxstat64.c, where it is another name of __lxstat64 on x86-64",
    "__tls_get_addr": "glibc sysdeps/generic/dl-tls.h and elf/dl-tls.c",
    # The older name of obstack_free.
    "_obstack_free": "glibc malloc/obstack.c",
    "__register_atfork": "glibc include/register-atfork.h",
    # Both take two pointers to the kernel's structures; the second of capset is const.
    "capget": "man 2 capget (Linux man-pages); glibc sysdeps/unix/sysv/linux/syscalls.list",
    "capset": "man 2 capget (Linux man-pages); glibc sysdeps/unix/sysv/linux/syscalls.list",
}


# gcc knows some functions by heart, and only then says anything about how they are declared.
BUILTINS = ["-fsyntax-only", "-Werror=builtin-declaration-mismatch"]


def check_fortified(entries, headers):
    """Those without a header: what is wrong with the ones something declares, and the ones that nothing does."""
    fortify = ["_GNU_SOURCE", "_FORTIFY_SOURCE=3"]
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "all.c")
        with open(path, "w") as out:
            out.write("\n".join(preamble(headers)) + "\n")
        seen = subprocess.run(
            ["gcc", "-std=gnu2x", "-O2", "-w", "-E", "-P", *[f"-D{d}" for d in fortify], path],
            check=True, capture_output=True, text=True,
        ).stdout
    # A declaration with a type that no function of the library has: only for its own functions does gcc object.
    probes = [f"struct odd {name}(struct odd *);" for name, *_ in entries]
    builtin = compile_c(["struct odd { int x; };"] + probes, [], False, BUILTINS)
    held = [
        entry for number, entry in enumerate(entries)
        if number + 2 in builtin or re.search(rf"\b{entry[0]}\s*\(", seen)
    ]
    lines = preamble(headers)
    at = {}
    for name, result, params, variadic in held:
        listed = ", ".join(params + (["..."] if variadic else [])) or "void"
        lines.append(f"{result} ({name})({listed});")
        at[len(lines)] = name
    found = compile_c(lines, fortify, False, ["-O2", *BUILTINS])
    stray = [m for n, m in found.items() if n not in at]
    if stray:
        sys.exit("errors outside the checks: " + "; ".join(stray[:5]))
    names = {entry[0] for entry in held}
    return [f"{at[n]}: {m}" for n, m in sorted(found.items())], [e[0] for e in entries if e[0] not in names]


def check_stops(entries, headers):
    """Call each one at the end of a function that returns a number: the compiler warns where the call comes back."""
    lines = preamble(headers)
    at = {}
    for number, (header, name, result, params, stops, variadic) in enumerate(entries):
        lines += [f"static __typeof__({p}) a{number}_{k};" for k, p in enumerate(params)]
        passed = ", ".join(f"a{number}_{k}" for k in range(len(params)))
        # The name in parentheses, so that a macro of this name is not what is called.
        lines.append(f"int t{number}(void) {{ ({name})({passed}); }}")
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
            unchecked.append((name, result, params, variadic))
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
    table = {e[1]: e for e in entries}
    table.update({n: ("", n, "", [], False, False) for n, *_ in unchecked})
    large_problems, large_checked, large_unchecked = check_large_files(table, headers)
    problems += large_problems
    fortified_problems, unheld = check_fortified(unchecked, headers)
    problems += fortified_problems
    problems += [f"{n}: no header, and NO_HEADER does not say where it is from" for n in unheld if n not in NO_HEADER]
    problems += [f"{n}: in NO_HEADER, and not in the table without a header" for n in NO_HEADER if table.get(n, "?")[0]]
    if not problems:
        problems = check_stops(entries, headers)
    for p in problems:
        print(p)
    print(f"{len(entries)} functions held against {len(headers)} headers, {len(unchecked)} have none")
    print(f"{len(unchecked) - len(unheld)} of those held against gcc and fortified headers")
    for n in unheld:
        print(f"no header: {n}: {NO_HEADER.get(n, 'UNKNOWN')}")
    print(f"{large_checked} names with 64 held against their headers; none declares that of:", " ".join(large_unchecked))
    if plain:
        print("agree only without _GNU_SOURCE:", " ".join(plain))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
