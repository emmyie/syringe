#!/usr/bin/env python3
"""To add a program: put its files into programs/, with a short header saying what it shows and why that is hard.
Name it in list.json: the functions to decompile (and files, flags or builds, if not the usual ones).
Run  check.py NAME --show  to see what comes out, and write what is not "right" under "expect".

check.py [NAME...] [--syringe PATH] [-j THREADS] [--show]     Run . .tools/env.sh first: it names clang.

Each program is built, then one function after the other is decompiled and put in the place of its machine code; the
program must print the same and end with the same status. Each time the globals are laid out in three ways: as
linked, in the opposite order, and far apart from each other. So C that names the neighbour of an array, or keeps an
address of the old program, is caught. Once more it is built so that it stops where C leaves the behaviour undefined, as
where signed numbers overflow. list.json says for every function what is expected:

    right                    right, warns: PART [| PART]      (every warning holds a part, every part is in one)
    refused: PART            wrong / no build (both may add  , warns: PART)

A build ending in "-strip" is decompiled without its symbols. The default is "right". "expect" maps patterns over
"FUNCTION BUILD" to these; the last one that fits counts.
With "arm64": true the program and the C are compiled for ARM64 too, and must print the same there: what is laid out
otherwise on another machine, as a list of variable arguments is, may not be in the C. The program can only use printf
(arm64/runtime.c), and none of the data of the program may be named in the C.
Where "arguments" gives a function's number of parameters, another number counts as a warning "takes N arguments,
not M".
Anything else than what is expected fails the run, also if it is better.
"""
import argparse, concurrent.futures, fnmatch, hashlib, json, os, pathlib, re, shutil, subprocess, sys, tarfile, tempfile, threading

here = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(here.parents[1] / 'ssa_real'))
from mixed import COMPILERS, run  # noqa: E402

BUILDS = ['gcc-O0', 'gcc-O2', 'clang-O0', 'clang-O2']
LAYOUTS = ['linked', 'turned', 'apart']
DATA = ('.data.', '.bss.', '.rodata.')
# Stops where the behaviour is undefined. What a compiler makes of that today can be right by luck.
TRAPS = ['-fsanitize=undefined', '-fsanitize-trap=all']
# What the C may count on: no system header but these.
HEADERS = ''.join(f'#include <{name}.h>\n' for name in ('stdint', 'stddef', 'stdbool'))


class Broken(Exception):
    """The test itself cannot run: not an answer of the decompiler."""


def must(*words):
    done = run(*words)
    if done.returncode != 0:
        raise Broken(f'{" ".join(map(str, words))}\n{done.stderr[:2000]}')
    return done.stdout


def outcome(program):
    try:
        done = run('./' + program.name, cwd=program.parent, timeout=3)
    except subprocess.TimeoutExpired:
        return 'does not end'
    return (done.returncode, done.stdout)


def variables(objects):
    """[(object, section, name, alignment)] of the global data that has a section of its own."""
    found = []
    for obj in objects:
        aligned = {m[1]: 2 ** int(m[2]) for m in re.finditer(r'^ *\d+ (\S+) .*2\*\*(\d+)', must('objdump', '-h', '-w', obj), re.M)}
        for line in must('objdump', '-t', obj).splitlines():
            m = re.match(r'[0-9a-f]+ g.{5}O (\S+)\t([0-9a-f]+) +(?:\.\w+ )?(\S+)$', line)
            if m and m[1].startswith(DATA):
                found.append((obj, m[1], m[3], aligned[m[1]], int(m[2], 16)))
    return found


def placed(layout, work, objects, found, skew):
    """The objects to link for a layout, and what the linker has to be told."""
    if layout == 'linked':
        return objects, []
    renames, told, free = {}, [], 0x20000000
    for n, (obj, section, name, align, size) in enumerate(found):
        if layout == 'turned':
            address = (free + align - 1) // align * align
            free = address + size
        else:
            # Aligned as much as the variable asks for and no more, unless the list moves it further off.
            address = 0x30000000 + n * 0x100000 + skew.get(name, max(align, 4))
        renames.setdefault(obj, []).extend(['--rename-section', f'{section}=.moved{n}'])
        if layout == 'apart' and name in skew:  # or the linker rounds the address up again
            renames[obj].extend(['--set-section-alignment', f'{section}=1'])
        told.append(f'-Wl,--section-start=.moved{n}={address:#x}')
    moved = []
    for obj in objects:
        new = work / f'{layout}_{obj.name}'
        must('objcopy', *renames.get(obj, []), obj, new)
        moved.append(new)
    return moved, told


def parameters(code, function):
    """How many parameters the definition of the function has."""
    start = re.search(rf'^[^\n;=]*\b{function}\(', code, re.M)
    depth, commas, at = 1, 0, start.end() if start else len(code)
    while depth and at < len(code):
        depth += {'(': 1, ')': -1}.get(code[at], 0)
        commas += depth == 1 and code[at] == ','
        at += 1
    inside = code[start.end():at - 1].strip() if start else ''
    return 0 if inside in ('', 'void') else commas + 1


# The relinks are most of the work, and the gold linker is several times as fast. Without it, the usual one.
QUICK = ['-fuse-ld=gold'] if shutil.which('ld.gold') else []


# Keep the names that compilers give to texts and drop again, like .LC3.
LABELS = ['-Wa,-L']


def labels(obj):
    """{label: (section, its bytes)} of the local data of an object. A text has no size and goes up to its 0."""
    sections = {m[1]: (int(m[2], 16), int(m[3], 16)) for m in
                re.finditer(r'^ *\d+ (\S+) +([0-9a-f]+) +\S+ +\S+ +([0-9a-f]+) ', must('objdump', '-h', '-w', obj), re.M)}
    whole, found = obj.read_bytes(), {}
    for line in must('objdump', '-t', obj).splitlines():
        m = re.match(r'([0-9a-f]+) l.{6} (\S+)\t([0-9a-f]+) (\S+)$', line)
        if m and m[2].startswith(('.rodata', '.data')) and m[2] in sections and m[4] != m[2]:
            size, start = sections[m[2]]
            at, count = int(m[1], 16), int(m[3], 16)
            data = whole[start + at:start + size]
            found[m[4]] = data[:count] if count else data[:data.find(0) + 1]
    return found


def emulator():
    """The ARM64 emulator, unpacked from what gate/fetch.py or tools/fuzz/setup_tools.py has downloaded. Nothing is
    downloaded here."""
    root = here.parents[2]
    kept = root / 'build/fuzz/qemu'
    with UNPACKING:
        if not any(kept.rglob('qemu-aarch64')):
            pin = json.loads((root / 'gate/deps.json').read_text())['qemu']
            file = pin['url'].rsplit('/', 1)[1]
            trees = (root, (root / '.tools').resolve().parent)
            archive = next((a for a in [root / 'build/fuzz/dl' / file, *(t / 'gate/out/deps' / pin['sha256'][:16] / file for t in trees)]
                            if a.is_file()), None)
            if archive is None or hashlib.sha256(archive.read_bytes()).hexdigest() != pin['sha256']:
                raise Broken('no emulator for ARM64: run tools/fuzz/setup_tools.py once')
            with tarfile.open(archive) as inside:
                inside.extractall(kept, filter='data')
        return next(kept.rglob('qemu-aarch64'))


UNPACKING = threading.Lock()


class Arm64:
    """The program compiled for ARM64, to link the C into. Nothing of the decompiler's machine is in it."""

    def __init__(self, name, sources, work, wanted):
        self.emulator, self.work, self.wanted = emulator(), work, wanted
        self.bin = next((here.parents[2] / '.tools/llvm/usr/lib/llvm').glob('*/bin'))
        if any(s.suffix != '.c' for s in sources):
            raise Broken(f'{name}: "arm64" is for programs that are all C')
        self.objects = []
        for source in [*sources, here / 'arm64/runtime.c']:
            self.objects.append(work / f'arm64_{source.stem}.o')
            must(*self.compiler(), '-c', source, '-o', self.objects[-1])
        self.link(self.objects, work / 'arm64')
        if self.outcome(work / 'arm64') != wanted:
            raise Broken(f'{name}: the original itself behaves differently on ARM64: {self.outcome(work / "arm64")}')

    def compiler(self):
        return [*COMPILERS['clang'], '--target=aarch64-linux-gnu', '-O2', '-w', '-ffreestanding', '-fno-builtin', '-fsigned-char',
                '-nostdlibinc', '-fno-pie', '-I', here / 'arm64', '-I', here.parents[2] / 'tools/fuzz/include']

    def link(self, objects, out):
        return run(*COMPILERS['clang'], '--target=aarch64-linux-gnu', '-nostdlib', '-static', f'--ld-path={self.bin}/ld.lld', *objects, '-o', out)

    def outcome(self, program):
        try:
            done = run(self.emulator, program, timeout=20)
        except subprocess.TimeoutExpired:
            return 'does not end'
        return (done.returncode, done.stdout)

    def check(self, function, source):
        """Nothing if the C does the same there, else (kind, what is the matter)."""
        new, out = self.work / f'arm64_new_{function}.o', self.work / f'arm64_with_{function}'
        built = run(*self.compiler(), '-c', source, '-o', new)
        weak = []
        for obj in self.objects:
            weak.append(self.work / f'arm64_weak_{function}_{obj.name}')
            must(self.bin / 'llvm-objcopy', f'--weaken-symbol={function}', obj, weak[-1])
        linked = self.link([new, *weak], out) if built.returncode == 0 else built
        if linked.returncode != 0:
            return 'no build', 'arm64: ' + ' '.join(linked.stderr.split())[-200:]
        said = self.outcome(out)
        return None if said == self.wanted else ('wrong', f'arm64: {str(said)[:80]} instead of {str(self.wanted)[:80]}')


class Build:
    """One program, built one way."""

    def __init__(self, name, entry, build, work):
        self.compiler, level, *strip = build.split('-')
        self.level = '-' + level
        self.work, self.skew = work, entry.get('skew', {})
        self.arguments = entry.get('arguments', {})
        self.flags = entry.get('flags', []) or ['-fno-pie', '-no-pie']
        self.pie = '-pie' in self.flags
        self.use = entry.get('use', []) + [['gcc', '-O2'], ['clang', '-O2']]
        sources = [here / 'programs' / f for f in entry.get('files', [name + '.c'])]
        exact, self.objects, self.labelled = [], [], []
        for n, source in enumerate(sources):
            for kind, more, into in (('exact', [], exact), ('labels', LABELS, self.labelled), ('part', ['-fdata-sections', *LABELS], self.objects)):
                if kind == 'part' and self.compiler == 'gcc':
                    more = more + ['-fno-ipa-ra']  # a caller must not count on what the replaced callee leaves alone
                into.append(work / f'{kind}{n}.o')
                must(*COMPILERS[self.compiler], self.level, '-w', *self.flags, *more, '-c', source, '-o', into[-1])
        self.program = work / 'first'
        self.link(exact, [], self.program)
        # The same program with those names, only to look them up.
        self.link(self.labelled, ['-Wl,--discard-none'], work / 'labelled')
        self.places = {}
        if must('nm', '-n', '--defined-only', '-g', work / 'labelled') == must('nm', '-n', '--defined-only', '-g', self.program):
            for line in must('nm', '--defined-only', work / 'labelled').splitlines():
                at, type_, name = line.split(maxsplit=2)
                if type_ in 'rd':
                    self.places.setdefault(int(at, 16), []).append(name)
        self.stripped = None
        if strip:
            self.stripped = work / 'stripped'
            must('strip', self.program, '-o', self.stripped)
        self.wanted = outcome(self.program)
        if self.wanted == 'does not end':
            raise Broken(f'{name} {build}: the original does not end')
        self.name, self.checked = f'{name} {build}', set()
        self.arm64 = Arm64(name, sources, work, self.wanted) if entry.get('arm64') else None
        lines = [line.split() for line in must('nm', self.program).splitlines()]
        at = {words[2]: int(words[0], 16) for words in lines if len(words) == 3}
        found = sorted(variables(self.objects), key=lambda v: at.get(v[2], 0), reverse=True)
        self.layouts = {layout: placed(layout, work, self.objects, found, self.skew) for layout in LAYOUTS}

    def sound(self, layout):
        """Before an answer is blamed for a layout: the original, linked that way, must behave as before."""
        # A variable that is moved off its alignment may only be used by the decompiled function.
        if layout in self.checked or (layout == 'apart' and self.skew):
            return
        again = self.work / 'again'
        self.link(*self.layouts[layout], again, QUICK)
        if outcome(again) != self.wanted:
            raise Broken(f'{self.name}: the original itself behaves differently with its globals {layout}')
        self.checked.add(layout)

    def linker(self, objects, told, out, how=()):
        """The command that links objects of any of the compilers."""
        return ['gcc', *how, '-pie' if self.pie else '-no-pie', *objects, *told, '-o', out]

    def link(self, objects, told, out, how=()):
        must(*self.linker(objects, told, out, how))

    def decompile(self, syringe, function):
        """The decompiler's answer, its C with the program's own names, and what the linker has to be told."""
        if not self.stripped:
            got = run(syringe, 'decompile', self.program, function, timeout=30)
            return got, got.stdout, []
        symbols = []  # (address, size, type, name)
        for line in must('nm', '-S', self.program).splitlines():
            words = line.split()
            if len(words) >= 3:
                symbols.append((int(words[0], 16), int(words[1], 16) if len(words) == 4 else 0, words[-2], words[-1]))
        at = next(a for a, _, _, name in symbols if name == function)
        got = run(syringe, 'decompile', self.stripped, hex(at), timeout=30)
        code, told = got.stdout, []
        for made in sorted(set(re.findall(r'\b[a-zA-Z]\w*_[0-9a-f]+\b', code))):
            address = int(made.rsplit('_', 1)[1], 16)
            for start, size, type_, name in symbols:
                if start == address and type_ in 'Tt':
                    code = re.sub(rf'\b{made}\b', name, code)
                elif type_ in 'BDRG' and start <= address < start + size:
                    told.append(f'-Wl,--defsym={made}={name}+{address - start}')
        return got, code, told

    def counts(self, function):
        """Whether the program calls the function at all: a compiler may have put its body into the caller."""
        source, stop = self.work / f'stop_{function}.c', self.work / f'stop_{function}.o'
        source.write_text(f'void {function}(void) {{ __builtin_trap(); }}\n')
        must('gcc', '-w', '-fPIE' if self.pie else '-fno-pie', '-c', source, '-o', stop)
        weak = [self.work / f'stop_{function}_{obj.name}' for obj in self.objects]
        for obj, out in zip(self.objects, weak):
            must('objcopy', f'--weaken-symbol={function}', obj, out)
        self.link([stop, *weak], [], self.work / 'stopped', QUICK)
        return outcome(self.work / 'stopped') != self.wanted

    def declared(self, syringe, function, obj):
        """{name: (label, offset)} for the constants that the C only declares: which data of the original stands at their
        address, or around it."""
        known = {line.split()[-1] for o in self.objects for line in must('nm', '-g', o).splitlines()}
        missing = {line.split()[-1] for line in must('nm', '-u', obj).splitlines()} - known
        if not missing or not self.places:
            return {}
        at = next(int(l.split()[0], 16) for l in must('nm', self.program).splitlines() if l.split()[-1] == function)
        request = self.work / 'request.json'
        request.write_text(json.dumps({'protocol': 1, 'program': str(self.stripped or self.program), 'functions': [hex(at)]}))
        try:
            refs = json.loads(run(syringe, 'answer', request, timeout=30).stdout)['results'][0].get('refs', {})
        except (ValueError, LookupError, subprocess.TimeoutExpired):
            return {}
        before, after = [labels(o) for o in self.labelled], [labels(o) for o in self.objects]
        found = {}
        for name in sorted(missing & set(refs)):
            address = int(refs[name], 16)
            # What begins there comes first, then what begins closest in front of it and goes on beyond it.
            for start in sorted((a for a in self.places if a <= address), reverse=True):
                for label in self.places[start]:
                    # The same data under the same name in one object, or it is not known to be the same.
                    owners = [n for n in range(len(after)) if label in after[n]]
                    if len(owners) == 1 and before[owners[0]].get(label) == after[owners[0]][label] \
                            and address - start < max(len(after[owners[0]][label]), 1):
                        found.setdefault(name, (label, address - start))
                if name in found or address - start > 0x10000:
                    break
        return found

    def check(self, syringe, function):
        """(kind, reason, warnings, detail)"""
        try:
            got, code, names = self.decompile(syringe, function)
        except subprocess.TimeoutExpired:
            return 'no answer', '', [], 'the decompiler does not end'
        warnings = re.findall(r'^(?:syringe: )?warning: .*? at 0x[0-9a-f]+: (.*)$', got.stderr, re.M)
        refused = re.search(r'^(?:syringe: )?refused: .*? at 0x[0-9a-f]+: (.*)$', got.stderr, re.M)
        if got.returncode == 1 and refused:
            return 'refused', refused[1], warnings, ''
        if got.returncode != 0:
            return 'no answer', '', warnings, f'status {got.returncode}: {got.stderr.strip()[-300:]}'
        count = parameters(code, function)
        if function in self.arguments and count != self.arguments[function]:
            warnings.append(f'takes {count} arguments, not {self.arguments[function]}')
        source = self.work / f'{function}.c'
        source.write_text(HEADERS + code)
        kind, detail = 'right', []
        weakened = {}
        for layout, (objects, _) in self.layouts.items():
            weakened[layout] = [self.work / f'weak_{function}_{obj.name}_{layout}.o' for obj in objects]
            for obj, weak in zip(objects, weakened[layout]):
                must('objcopy', f'--weaken-symbol={function}', obj, weak)
        for compiler, level, traps in [(*use, []) for use in self.use] + [('clang', '-O1', TRAPS)]:
            new = source.with_name(f'{function}_{compiler}{level}{"_traps" if traps else ""}.o')
            # main is printed with the types the machine code shows, which only a freestanding compiler takes.
            own = ['-ffreestanding'] if function == 'main' else []
            # -mstackrealign: GCC leaves the stack unaligned where it calls a function of its own that does not need it
            # aligned. The C that stands in for that function may need it.
            built = run(*COMPILERS[compiler], level, '-w', '-fno-stack-protector', '-mstackrealign', *traps,
                        '-fPIE' if self.pie else '-fno-pie', *own,
                        '-c', source, '-o', new)
            if built.returncode != 0:
                said_first = next((l for l in built.stderr.splitlines() if 'error' in l), built.stderr.strip())
                return 'no build', '', warnings, f'{compiler} {level}: {said_first}'
            found = self.declared(syringe, function, new)
            for layout in self.layouts if found else ():
                for weak in weakened[layout]:
                    must('objcopy', *(f'--globalize-symbol={label}' for label, _ in found.values()), weak)
            names = names + [f'-Wl,--defsym={name}={label}+{off}' for name, (label, off) in found.items()]
            for layout, (_, told) in self.layouts.items():
                if traps and layout != 'linked':
                    continue
                second = self.work / 'second'
                second.unlink(missing_ok=True)
                linked = run(*self.linker([new, *weakened[layout]], [*told, *names], second, QUICK))
                if linked.returncode != 0:
                    self.sound(layout)
                    kind = 'no build'
                    detail.append(f'{compiler} {level}{" with traps" if traps else ""}, {layout}: ' + ' '.join(linked.stderr.split())[-200:])
                    continue
                said = outcome(second)
                if said != self.wanted:
                    self.sound(layout)
                    kind = 'wrong' if kind == 'right' else kind
                    detail.append(f'{compiler} {level}{" with traps" if traps else ""}, {layout}: {str(said)[:80]} instead of {str(self.wanted)[:80]}')
        if self.arm64 and kind == 'right' and (matter := self.arm64.check(function, source)):
            kind = matter[0]
            detail.append(matter[1])
        return kind, '', warnings, '; '.join(detail[:3])


def one(syringe, root, name, entry, build):
    """[(function, build, result)] of one build of one program."""
    work = root / f'{name}-{build}'
    work.mkdir()
    built = Build(name, entry, build, work)
    symbols = {line.split()[-1] for line in must('nm', built.program).splitlines()}
    lost = [f for f in entry['functions'] if f not in symbols]
    if lost:
        raise Broken(f'{name} {build}: the compiler left no function {", ".join(lost)}')
    idle = [f for f in entry['functions'] if not built.counts(f)]
    if idle:
        raise Broken(f'{name} {build}: nothing calls {", ".join(idle)}, so any answer would be right (noinline?)')
    return [(f, build, built.check(syringe, f)) for f in entry['functions']]


def said(result):
    """A result as list.json would write it."""
    kind, reason, warnings, _ = result
    if kind == 'refused':
        return f'refused: {reason}'
    return kind + (', warns: ' + ' | '.join(dict.fromkeys(warnings)) if warnings else '')


def rank(kind, warns):
    if kind == 'right':
        return 3 if warns else 4
    if kind == 'refused':
        return 2
    return 1 if warns else 0


def judge(expected, result):
    """Nothing if the result is as expected, else what is the matter."""
    kind, reason, warnings, _ = result
    wanted, _, warns = expected.partition(', warns: ')
    if wanted.startswith('refused: '):
        wanted, part = 'refused', wanted[len('refused: '):]
        if kind == 'refused' and part in reason:
            return None
    elif kind == wanted:
        parts = warns.split(' | ') if warns else []
        if all(any(p in w for w in warnings) for p in parts) and all(any(p in w for p in parts) for w in warnings):
            return None
    was, now = rank(wanted, warns), rank(kind, warnings)
    if now > was:
        return 'better than expected: update the list'
    return 'worse than expected' if now < was else 'not what the list says'


def main():
    options = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    options.add_argument('names', nargs='*')
    options.add_argument('--syringe', default=here.parents[2] / 'build/bin/syringe')
    options.add_argument('-j', type=int, default=4)
    options.add_argument('--show', action='store_true', help='print every result')
    args = options.parse_args()
    syringe = pathlib.Path(args.syringe).resolve()
    listed = json.loads((here / 'list.json').read_text())
    if not syringe.is_file():
        sys.exit(f'no decompiler at {syringe}; build it with tools/build.py build syringe')
    for words in COMPILERS.values():
        if not shutil.which(words[-1]):
            sys.exit(f'no compiler {words[-1]}; run . .tools/env.sh first')
    unknown = [n for n in args.names if n not in listed]
    if unknown:
        sys.exit(f'not in list.json: {" ".join(unknown)}')
    faults, count, open_ones = [], 0, set()
    if not args.names:
        used = {f for name, e in listed.items() for f in e.get('files', [name + '.c'])}
        faults += [f'programs/{p.name}: not named in list.json' for p in sorted((here / 'programs').iterdir()) if p.name not in used]
    with tempfile.TemporaryDirectory() as temporary, concurrent.futures.ThreadPoolExecutor(args.j) as pool:
        jobs = {}
        for name in args.names or listed:
            for build in listed[name].get('builds', BUILDS):
                jobs[pool.submit(one, syringe, pathlib.Path(temporary), name, listed[name], build)] = (name, build)
        for job, (name, _) in jobs.items():
            try:
                results = job.result()
            except Broken as error:
                faults.append(f'the test cannot run: {error}')
                continue
            for function, build, result in results:
                count += 1
                expected = 'right'
                for pattern, value in listed[name].get('expect', {}).items():
                    if fnmatch.fnmatchcase(f'{function} {build}', pattern):
                        expected = value
                matter = judge(expected, result)
                line = f'{name} {function} {build}: {said(result)}'
                if args.show:
                    print(line + (f'  [{result[3]}]' if result[3] else ''))
                if matter:
                    faults.append(f'{matter}: {line}\n    expected {expected}' + (f'\n    {result[3]}' if result[3] else ''))
                if not expected.startswith('right'):
                    open_ones.add(name)
    for line in faults:
        print('FAULT', line)
    print(f'{count} answers from {len(args.names or listed)} programs, {len(open_ones)} programs with an open cause, '
          f'{len(faults)} faults')
    sys.exit(1 if faults or not count else 0)


main()
