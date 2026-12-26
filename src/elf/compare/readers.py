"""What an image of an ELF file should hold, worked out from what GNU readelf, llvm-readelf, nm and objdump
say about the file. Nothing here shares code with the loader."""
import os
import pathlib
import re
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[3]
LLVM = ROOT / ".tools" / "llvm" / "usr" / "lib" / "llvm" / "21" / "bin"
ENV = dict(os.environ, LC_ALL="C", DEBUGINFOD_URLS="")


def run(*command):
    done = subprocess.run([str(c) for c in command], capture_output=True, env=ENV)
    return done.stdout.decode("utf-8", "replace")


class Refused(Exception):
    pass


class Elf:
    def __init__(self, path):
        self.path = path
        self.data = pathlib.Path(path).read_bytes()
        head = run("readelf", "-hW", path)
        self.movable = bool(re.search(r"Type:\s+DYN", head))
        self.entry = int(re.search(r"Entry point address:\s+0x([0-9a-f]+)", head).group(1), 16)
        self._program_headers()
        dynamic = run("readelf", "-dW", path)
        self.has_dynamic = any(h[0] == "DYNAMIC" for h in self.headers)
        self.needed = "(NEEDED)" in dynamic
        self.loader = self.has_dynamic and (self.needed or any(h[0] == "INTERP" for h in self.headers))
        self.tags = re.findall(r"^[ \t]*0x[0-9a-f]+ \((\S+)\)[ \t]*(.*)$", dynamic, re.M)
        self.init_fini = [int(m, 16) for m in re.findall(r"\((?:INIT|FINI)\)\s+0x([0-9a-f]+)", dynamic)]
        self._sections()
        self._symbols()
        self._relocations()

    def _program_headers(self):
        self.headers = []
        for m in re.finditer(r"^\s+([A-Z_]+)\s+0x([0-9a-f]+) 0x([0-9a-f]+) 0x[0-9a-f]+ 0x([0-9a-f]+) "
                             r"0x([0-9a-f]+) ([R W E]{3}) 0x", run("readelf", "-lW", self.path), re.M):
            kind, offset, address, filesz, memsz, flags = m.groups()
            self.headers.append((kind, int(offset, 16), int(address, 16), int(filesz, 16), int(memsz, 16), flags))
        self.loads = sorted((h for h in self.headers if h[0] == "LOAD" and h[4]), key=lambda h: h[2])

    def near(self, a):
        return any(l[2] <= a <= l[2] + l[4] for l in self.loads)

    def executable(self, a):
        return any("E" in l[5] and l[2] <= a < l[2] + l[4] for l in self.loads)

    def spans(self, a, n):
        return any(l[2] <= a and a + n <= l[2] + l[4] for l in self.loads)

    def segments(self):
        """[(start, size, read, write, execute, settled, offset in file, bytes from the file)]"""
        relro = [h for h in self.headers if h[0] == "GNU_RELRO"][:1] if self.loader else []
        out = []
        for _, offset, start, filesz, memsz, flags in self.loads:
            end = start + memsz
            cuts = [(start, end, False)]
            if relro and "W" in flags:
                low = relro[0][2] // 4096 * 4096
                high = (relro[0][2] + relro[0][4]) // 4096 * 4096
                low, high = min(max(low, start), end), min(max(high, start), end)
                if low < high:
                    cuts = [(start, low, False), (low, high, True), (high, end, False)]
            for a, b, settled in cuts:
                if a < b:
                    have = max(0, min(b, start + filesz) - a)
                    out.append((a, b - a, "R" in flags, "W" in flags, "E" in flags, settled,
                                offset + (a - start), have))
        return out

    def _sections(self):
        self.sections = []
        pattern = (r"^\s*\[\s*(\d+)\] (.*?)\s+([A-Z][A-Z0-9_]*(?:\([A-Z_]+\))?|[A-Z]+\+0x[0-9a-f]+|"
                   r"<[^>]*>)\s+([0-9a-f]{16}) ([0-9a-f]+) ([0-9a-f]+) ([0-9a-f]+)\s+([A-Za-z]*)\s+\d+\s+\d+\s+\d+$")
        for m in re.finditer(pattern, run("readelf", "-SW", self.path), re.M):
            number, name, kind, address, offset, size, _, flags = m.groups()
            if number != "0":
                self.sections.append((name, kind, int(address, 16), int(offset, 16), int(size, 16), flags))

    def image_sections(self):
        return {(name, a, size, True, "W" in f, "X" in f) for name, kind, a, _, size, f in self.sections
                if "A" in f and size and not ("T" in f and kind == "NOBITS") and self.spans(a, size)}

    def _symbols(self):
        """self.dynsym: {number: symbol}, self.symtab: [symbol]."""
        self.dynsym, self.symtab = {}, []
        row = re.compile(r"^\s*(\d+): ([0-9a-f]{16})\s+(\d+|0x[0-9a-f]+) +(<[^>]*>: \d+|\S+)\s+(<[^>]*>: \d+|\S+)"
                         r"\s+(\S+)(?:\s+\[[^\]]*\])?\s+(\S+)(?: (.*))?$")
        table = None
        # --use-dynamic would read the dynamic segment, but then versions are not printed.
        for line in run("readelf", "-sW", self.path).splitlines():
            m = re.match(r"Symbol table '(\S+)'", line)
            if m:
                table = m.group(1)
                continue
            m = row.match(line)
            if not m or table not in (".dynsym", ".symtab"):
                continue
            number, value, size, kind, bind, _, section, name = m.groups()
            if "10" in kind and "specific" in kind:
                kind = "IFUNC"
            name, version, default = name or "", "", True
            numbered = re.search(r" \((\d+)\)$", name)
            if numbered:
                name = name[:numbered.start()]
            if "@" in name:
                name, at, version = name.partition("@")
                # A version that the file needs is printed with a number, one that it defines without; "@@" marks
                # the default one.
                default = version.startswith("@") or bool(numbered)
                version = version.lstrip("@")
            symbol = dict(value=int(value, 16), size=int(size, 0), kind=kind, bind=bind, section=section,
                          name=name, version=version, default=default)
            if table == ".dynsym":
                self.dynsym[int(number)] = symbol
            else:
                self.symtab.append(symbol)

    def defined(self, s):
        return (s["section"] not in ("UND", "ABS") and s["kind"] not in ("SECTION", "FILE", "TLS")
                and s["name"] != "" and self.near(s["value"]))

    def image_symbols(self):
        """{(address, name): (size, kind, global)}"""
        ranks = {"func": 2, "object": 1, "other": 0}
        kinds = {"FUNC": "func", "OBJECT": "object", "COMMON": "object"}
        out = {}
        for s in list(self.dynsym.values()) + self.symtab:
            if not self.defined(s):
                continue
            name = s["name"] if s["default"] or not s["version"] else f'{s["name"]}@{s["version"]}'
            size, kind, globl = out.get((s["value"], name), (0, "other", False))
            new = kinds.get(s["kind"], "other")
            out[(s["value"], name)] = (max(size, s["size"]), new if ranks[new] > ranks[kind] else kind,
                                       globl or s["bind"] != "LOCAL")
        return out

    def _relocations(self):
        """self.relocations: {address: (type, symbol number, addend or None)}"""
        self.relocations = {}
        alloc = {name for name, _, _, _, _, flags in self.sections if "A" in flags}
        section = None
        for line in run("readelf", "-rW", self.path).splitlines():
            m = re.match(r"Relocation section '(\S+)'", line)
            if m:
                section = m.group(1)
                continue
            m = re.match(r"^([0-9a-f]{16})\s+([0-9a-f]{16}) (R_X86_64_\w+|unrecognized: \w+)\s*(.*)$", line)
            if not m or section not in alloc:
                continue
            at, info, kind, rest = m.groups()
            addend = re.search(r"(?:^|([+-]) )([0-9a-f]+)$", rest)
            value = 0
            if addend:
                value = int(addend.group(2), 16) * (-1 if addend.group(1) == "-" else 1)
            self.relocations[int(at, 16)] = (kind.removeprefix("R_X86_64_"), int(info, 16) >> 32, value)
        # The packed table, decoded by the other reader.
        if any(kind == "RELR" for _, kind, _, _, _, _ in self.sections):
            relr = {name for name, kind, _, _, _, _ in self.sections if kind == "RELR"}
            for line in run(LLVM / "llvm-readelf", "-rW", self.path).splitlines():
                m = re.match(r"Relocation section '(\S+)'", line)
                if m:
                    section = m.group(1)
                    continue
                # "0001:  0000000000055157 0000000000006b78", then further addresses of the same entry.
                m = re.match(r"^(?:\d+:\s+[0-9a-f]{16})?\s+([0-9a-f]{16})(?:\s.*)?$", line)
                if m and section in relr:
                    at = int(m.group(1), 16)
                    self.relocations[at] = ("RELATIVE", 0, self.word(at))

    def word(self, a):
        for _, offset, start, filesz, _, _ in self.loads:
            if start <= a < start + filesz:
                return int.from_bytes(self.data[offset + a - start:offset + a - start + 8], "little")
        return 0

    def imports(self):
        """{(name, version): kind}"""
        kinds = {"FUNC": "func", "IFUNC": "func", "OBJECT": "object", "COMMON": "object", "TLS": "object"}
        copied = {number for kind, number, _ in self.relocations.values() if kind == "COPY"}
        out = {}
        for number, s in sorted(self.dynsym.items()):
            outside = s["section"] == "UND" and s["bind"] != "LOCAL"
            if number and s["name"] and (outside or number in copied):
                out.setdefault((s["name"], s["version"]), kinds.get(s["kind"], "other"))
        return out

    def weak_imports(self):
        """{(name, version): whether every entry for it is undefined and weak}"""
        out, wanted = {}, self.imports()
        for s in self.dynsym.values():
            key = (s["name"], s["version"])
            if key in wanted:
                out[key] = out.get(key, True) and s["section"] == "UND" and s["bind"] == "WEAK"
        return out

    def image_relocations(self):
        """{address: (bytes, what the image holds there or None, value)}. value: ("inside", a),
        ("import", (name, version), addend) or ("other", number of the type)."""
        numbers = {"64": 1, "PC32": 2, "COPY": 5, "GLOB_DAT": 6, "JUMP_SLOT": 7, "RELATIVE": 8, "32": 10,
                   "32S": 11, "DTPMOD64": 16, "DTPOFF64": 17, "TPOFF64": 18, "DTPOFF32": 21, "TPOFF32": 23,
                   "PC64": 24, "SIZE32": 32, "SIZE64": 33, "TLSDESC": 36, "IRELATIVE": 37}
        out = {}
        mask = (1 << 64) - 1
        for at, (kind, number, addend) in self.relocations.items():
            s = self.dynsym.get(number)
            if kind == "NONE":
                continue
            if kind == "COPY":
                if s["size"]:
                    out[at] = (s["size"], 0, ("other", 5))
                continue
            if kind == "TLSDESC":
                out[at] = (16, 0, ("other", 36))
                continue
            width = 4 if kind in ("32", "32S", "PC32", "DTPOFF32", "TPOFF32", "SIZE32") else 8
            unknown = (width, 0, ("other", numbers.get(kind, -1)))
            if kind == "RELATIVE":
                out[at] = (8, addend & mask, ("inside", addend & mask))
            elif kind in ("64", "GLOB_DAT", "JUMP_SLOT", "32", "32S"):
                if s is None or number == 0:
                    out[at] = unknown
                elif s["section"] == "UND":
                    if s["name"] and s["bind"] != "LOCAL":
                        out[at] = (width, addend % (1 << (8 * width)), ("import", (s["name"], s["version"]), addend))
                    else:
                        out[at] = unknown
                elif s["kind"] in ("IFUNC", "TLS") or s["section"] == "ABS":
                    out[at] = unknown
                else:
                    to = (s["value"] + addend) & mask
                    out[at] = (width, to % (1 << (8 * width)), ("inside", to))
            else:
                out[at] = unknown
        out.update(self.by_the_loader())
        return out

    def by_the_loader(self):
        """What the loader fills in although no relocation asks for it: {address: as image_relocations}."""
        if not self.loader:
            return {}
        out = {}
        values = dict(self.tags)
        now = ("BIND_NOW" in values or "BIND_NOW" in values.get("FLAGS", "")
               or "NOW" in values.get("FLAGS_1", "").split())
        if "PLTGOT" in values and "JMPREL" in values and not now:
            for n in (1, 2):
                out[int(values["PLTGOT"], 16) + 8 * n] = (8, 0, ("other", 0x10000))
        tables = ("PLTGOT", "HASH", "STRTAB", "SYMTAB", "RELA", "REL", "JMPREL", "RELR", "GNU_HASH", "VERSYM")
        dynamic = [h for h in self.headers if h[0] == "DYNAMIC"][0][2]
        for n, (tag, _) in enumerate(self.tags):
            if tag == "DEBUG" or (self.movable and tag in tables):
                out[dynamic + 16 * n + 8] = (8, 0, ("other", 0x10002))
        return out

    def slots(self):
        """{import: the address the image should give as its slot}"""
        out = {}
        for wanted in ("JUMP_SLOT", "GLOB_DAT"):
            for at, (kind, number, _) in sorted(self.relocations.items()):
                s = self.dynsym.get(number)
                if kind == wanted and s and s["section"] == "UND" and s["name"]:
                    out.setdefault((s["name"], s["version"]), at)
        return out

    def stubs(self):
        """{import: addresses}, from the disassembly of the PLT sections."""
        through = {}
        for at, (kind, number, _) in self.relocations.items():
            s = self.dynsym.get(number)
            if kind in ("JUMP_SLOT", "GLOB_DAT") and s and s["section"] == "UND" and s["name"]:
                through[at] = (s["name"], s["version"])
        sections = [name for name, _, _, _, size, _ in self.sections if name.startswith(".plt") and size]
        out = {}
        if not sections:
            return out
        # -D: Go marks its PLT as data, and -d would then print no instructions.
        command = ["objdump", "-D", "--no-show-raw-insn", "-w"]
        for name in sections:
            command += ["-j", name]
        previous = []
        for line in run(*command, self.path).splitlines():
            m = re.match(r"^\s*([0-9a-f]+):\t(.*)$", line)
            if not m:
                previous = []
                continue
            at, text = int(m.group(1), 16), m.group(2).strip()
            jump = re.match(r"(?:bnd |notrack )*jmp\s+\*0x[0-9a-f]+\(%rip\)\s+# ([0-9a-f]+)", text)
            if jump and int(jump.group(1), 16) in through:
                start = previous[0] if previous and previous[1].startswith("endbr64") else at
                out.setdefault(through[int(jump.group(1), 16)], set()).add(start)
            previous = [at, text]
        return out

    def unwind_entries(self):
        """(the starts of the entries that begin as a function does, of those that do not), from readelf's
        interpreted frames: a function begins with CFA = rsp+8 and no register but the return address saved."""
        whole, inside = set(), set()
        if not (any(h[0] == "GNU_EH_FRAME" for h in self.headers) or any(s[0] == ".eh_frame" for s in self.sections)):
            return whole, inside
        text = run("readelf", "--debug-dump=frames-interp", "--debug-dump=no-follow-links", self.path)
        common, entries, current, columns, wanted = {}, [], None, [], False
        for line in text.splitlines():
            if line.startswith("Contents of the"):
                wanted, current = ".eh_frame " in line, None
                continue
            if not wanted:
                continue
            cie = re.match(r"^([0-9a-f]{8}) [0-9a-f]+ [0-9a-f]{8} CIE", line)
            fde = re.match(r"^[0-9a-f]{8} [0-9a-f]+ [0-9a-f]{8} FDE cie=([0-9a-f]{8}) pc=([0-9a-f]+)\.\.([0-9a-f]+)", line)
            if cie:
                current = common[cie.group(1)] = dict(row=None)
            elif fde:
                current = dict(row=None, cie=fde.group(1), start=int(fde.group(2), 16),
                               length=int(fde.group(3), 16) - int(fde.group(2), 16))
                entries.append(current)
            elif line.strip().startswith("LOC"):
                columns = line.split()[1:]
            elif current is not None and current["row"] is None and re.match(r"^[0-9a-f]{16} ", line):
                values = re.sub(r" \([a-z0-9]+\)", "", line).split()[1:]
                current["row"] = dict(zip(columns, values))
        for entry in entries:
            if entry["length"] == 0:
                continue
            row = entry["row"] or common.get(entry["cie"], {}).get("row")
            as_called = row is None or (row.get("CFA") == "rsp+8" and all(
                value in ("u", "s") for name, value in row.items() if name not in ("CFA", "ra")))
            (whole if as_called else inside).add(entry["start"])
        return whole, inside

    def starts(self):
        """(function starts, pieces): the unwind tables, the other code the file names, and the names of split-off
        parts that the tables say nothing about."""
        whole, inside = self.unwind_entries()
        for s in list(self.dynsym.values()) + self.symtab:
            if (s["kind"] == "FUNC" and self.defined(s) and re.search(r"\.cold(\.\d+)?$", s["name"])
                    and s["value"] not in whole):
                inside.add(s["value"])
        named = set(self.init_fini)
        named |= {addend for kind, _, addend in self.relocations.values() if kind == "IRELATIVE"}
        inside = {a for a in inside if self.executable(a)}
        return {a for a in whole | named if self.executable(a)} - inside, inside

    def nm_symbols(self):
        """(address, name without version) of what nm lists as defined, by both nm."""
        out = set()
        for tool in ("nm", LLVM / "llvm-nm"):
            for flags in (["--defined-only"], ["-D", "--defined-only"]):
                for line in run(tool, *flags, self.path).splitlines():
                    m = re.match(r"^([0-9a-f]{16}) (\S) (.+)$", line)
                    # a, N, n: absolute values and debug entries. Thread-local ones have small offsets.
                    if m and m.group(2) not in "aAnN":
                        out.add((int(m.group(1), 16), m.group(3).split("@")[0]))
        tls = {(s["value"], s["name"]) for s in list(self.dynsym.values()) + self.symtab
               if s["kind"] in ("TLS", "SECTION", "FILE") or s["section"] == "ABS"}
        return {(a, n) for a, n in out if (a, n) not in tls and self.near(a)}

    def llvm_imports(self):
        """Names that llvm-readelf lists as undefined."""
        out = set()
        for line in run(LLVM / "llvm-readelf", "--dyn-syms", "-W", self.path).splitlines():
            m = re.match(r"^\s*\d+: [0-9a-f]{16}\s+\d+ \S+\s+(?:GLOBAL|WEAK|UNIQUE)\s+\S+\s+UND (\S+)", line)
            if m:
                out.add(m.group(1).split("@")[0])
        return out
