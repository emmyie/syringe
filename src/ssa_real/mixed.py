#!/usr/bin/env python3
"""mixed.py SYRINGE [WORK]: whether decompiled functions still fit to the machine code around them.

Every file in programs/mixed has functions, each behind a line "//- NAME". A program is built from them, each compiled
for itself. Then one function after the other is replaced by its decompiled C, while all others stay as the first
compiler made them. BLOOD_CC is the clang to take, if there is one. The program has to print the same. A function that is refused is counted and not a fault,
and neither is one that is wrong with a warning.
"""
import os, pathlib, re, subprocess, sys, tempfile

here = pathlib.Path(__file__).resolve().parent
COMPILERS = {'gcc': ['gcc'], 'clang': ['sh', os.environ['BLOOD_CC']] if 'BLOOD_CC' in os.environ else ['clang']}
FLAGS = ['-fno-pie', '-w', '-fno-stack-protector']


def run(*words, **more):
    more.setdefault('timeout', 60)
    return subprocess.run([str(w) for w in words], capture_output=True, text=True, errors='replace', **more)


def pieces(path):
    """What stands in front of all functions, and the functions by name."""
    parts = re.split(r'^//- (\w+).*\n', path.read_text(), flags=re.M)
    return parts[0], dict(zip(parts[1::2], parts[2::2]))


def one(syringe, work, path, compiler, level):
    """The faults, and the functions that were refused, of one program compiled in one way."""
    head, functions = pieces(path)
    # The first part belongs to one object, the others only see the names.
    seen = re.sub(r'^(\w+ \w+) = [^;]*;', r'extern \1;', head, flags=re.M)
    objects = {}
    for name, text in {'': head, **functions}.items():
        source = work / f'part_{name}.c'
        source.write_text(text if name == '' else seen + text)
        objects[name] = source.with_suffix('.o')
        run(*COMPILERS[compiler], level, *FLAGS, '-c', source, '-o', objects[name], check=True)
    program = work / 'first'
    run(*COMPILERS[compiler], '-no-pie', *objects.values(), '-o', program, check=True)
    wanted = run(program)
    faults, refused = [], []
    for name in functions:
        if name == 'main':
            continue
        where = f'{path.stem} {compiler} {level} {name}'
        got = run(syringe, 'decompile', program, name)
        if got.returncode != 0:
            refused.append(f'{where}: {got.stderr.strip().splitlines()[-1]}')
            continue
        (work / 'new.c').write_text('#include <stdint.h>\n' + got.stdout)
        built = run(*COMPILERS[compiler], '-O2', *FLAGS, '-no-pie', work / 'new.c', *(o for n, o in objects.items() if n != name), '-o', work / 'second')
        if built.returncode != 0:
            faults.append(f'{where}: does not compile: {built.stderr.strip().splitlines()[0]}')
            continue
        second = run(work / 'second')
        if (second.returncode, second.stdout) != (wanted.returncode, wanted.stdout):
            (refused if 'warning:' in got.stderr else faults).append(f'{where}: prints {second.stdout[:80]!r}, not {wanted.stdout[:80]!r}')
    return faults, refused


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    syringe = pathlib.Path(sys.argv[1]).resolve()
    compilers = [c for c, words in COMPILERS.items() if run('sh', '-c', 'command -v "$1"', 'sh', words[-1]).returncode == 0]
    faults, refused = [], []
    with tempfile.TemporaryDirectory(dir=sys.argv[2] if len(sys.argv) > 2 else None) as work:
        for path in sorted((here / 'programs/mixed').glob('*.c')):
            for compiler in compilers:
                for level in ('-O0', '-O2'):
                    a, b = one(syringe, pathlib.Path(work), path, compiler, level)
                    faults += a
                    refused += b
    for line in faults:
        print('FAULT', line)
    for line in refused:
        print('refused or warned', line)
    print(f'{len(faults)} faults, {len(refused)} refused or wrong with a warning, with {" and ".join(compilers) or "no compiler"}')
    sys.exit(1 if faults or not compilers else 0)


if __name__ == '__main__':
    main()
