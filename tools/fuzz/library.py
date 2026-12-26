"""Programs with what real C has and the other generators lack: the C library's functions for texts and memory, with
their lengths, static variables in functions, recursion, tables of functions and variadic functions.

Every program has a defined meaning: each text ends inside its array, each length fits, each recursion has a bound on
its arguments, and only the sign of a comparison is used. Functions named fzx_ are not called by main() with arguments
of its own, because no arguments at random would mean anything to them."""
import random

LITERALS = ["", "a", "ab", "hello", "xy z", "0123456", "the quick fox", "%", "::", "abcabc"]
TYPES = ["int8_t", "uint8_t", "int16_t", "uint16_t", "int32_t", "uint32_t", "int64_t", "uint64_t"]

PROTOTYPES = """#include <stdint.h>
typedef int fz_va;
unsigned long strlen(const char *);
char *strcpy(char *, const char *);
char *strncpy(char *, const char *, unsigned long);
int strcmp(const char *, const char *);
int strncmp(const char *, const char *, unsigned long);
char *strchr(const char *, int);
void *memcpy(void *, const void *, unsigned long);
void *memmove(void *, const void *, unsigned long);
void *memset(void *, int, unsigned long);
int memcmp(const void *, const void *, unsigned long);
int snprintf(char *, unsigned long, const char *, ...);
int vsnprintf(char *, unsigned long, const char *, fz_va);
typedef uint64_t (*fz_fn)(uint64_t, uint64_t);"""


class Library:
    def __init__(self, seed):
        self.r = random.Random(f"library {seed}")
        self.texts, self.arrays, self.out, self.helpers = [], [], [PROTOTYPES], []
        self.made = 0

    def name(self, stem):
        self.made += 1
        return f"{stem}{self.made}"

    def literal(self, room):
        return self.r.choice([x for x in LITERALS if len(x) < room])

    def data(self):
        r = self.r
        for n in range(r.randint(3, 5)):
            size = r.choice([4, 6, 8, 12, 16])
            start = f' = "{self.literal(size)}"' if r.random() < 0.7 else ""
            self.out.append(f"char g_c{n}[{size}]{start};")
            self.texts.append((f"g_c{n}", size))
        for n in range(r.randint(3, 6)):
            t = r.choice(TYPES[:4] + ["int32_t", "uint64_t"])
            length = r.choice([2, 3, 4, 8, 8, 16])
            start = " = {" + ", ".join(str(r.randint(1, 120)) for _ in range(length)) + "}" if r.random() < 0.7 else ""
            self.out.append(f"{t} g_a{n}[{length}]{start};")
            self.arrays.append((f"g_a{n}", t, length))
            if r.random() < 0.3:
                self.out.append(f"uint64_t g_s{n} = {r.randint(1, 99)};")

    # ---- each gives the statements of one function; sum is what it returns, p its argument

    def text(self):
        r = self.r
        lines = []
        for _ in range(r.randint(3, 6)):
            (d, size), (s, _) = r.sample(self.texts, 2)
            kind = r.choice(["length", "copy", "bounded", "compare", "find", "format", "format", "walk", "poke",
                             "buffer", "names"])
            if kind == "length":
                lines.append(f"sum = sum * 31 + strlen({s});")
            elif kind == "copy":
                lines.append(f'strcpy({d}, "{self.literal(size)}");')
            elif kind == "bounded":
                lines.append(f"strncpy({d}, {s} + p % (strlen({s}) + 1), {size - 1});\n    {d}[{size - 1}] = 0;")
            elif kind == "compare":
                other = r.choice([d, f'"{r.choice(LITERALS)}"'])
                call = r.choice([f"strcmp({s}, {other})", f"strncmp({s}, {other}, {r.randint(0, 4)})"])
                lines.append(f"{{ int c = {call}; sum = sum * 3 + (uint64_t)((c > 0) - (c < 0) + 1); }}")
            elif kind == "find":
                lines.append(f"{{ char *at = strchr({s}, '{r.choice('abhx0 :')}'); "
                             f"sum = sum * 31 + (at ? (uint64_t)(at - {s}) : 99); }}")
            elif kind == "format":
                form, args = r.choice([("%d", "(int)p"), ("%s", s), ("%u:%x", "(unsigned)sum, p"), ("<%s,%d>", f"{s}, -3"),
                                       ("%c%%", "'A' + (int)(p % 26)"), ("%ld", "(long)sum"),
                                       ("%d %d %d %d %d", "1, (int)p, 3, (int)sum, 5")])
                lines.append(f'sum += (uint64_t)snprintf({d}, {r.choice([size, size, size // 2, 1])}, "{form}", {args});')
            elif kind == "walk":
                lines.append(f"for (char *q = {d}; *q != 0; q++) {{ sum = sum * 31 + (uint64_t)*q; "
                             f"*q = (char)(*q + (*q >= 'a' && *q < 'z')); }}")
            elif kind == "poke":
                lines.append(f"{d}[p % {size - 1}] = (char)('a' + p % 26);")
            elif kind == "buffer":
                buf, room = self.name("buf"), r.choice([8, 16, 24])
                lines.append(f'char {buf}[{room}] = "{self.literal(8)}";\n    sum += strlen({buf});\n'
                             f'    snprintf({buf}, sizeof {buf}, "%s-%u", {s}, p % 1000u);\n'
                             f"    sum = sum * 31 + strlen({buf}) + (uint64_t){buf}[p % (strlen({buf}) + 1)];")
            else:
                names, count = self.name("names"), r.randint(2, 4)
                values = ", ".join(f'"{r.choice(LITERALS)}"' for _ in range(count))
                self.out.append(f"const char *{names}[{count}] = {{{values}}};")
                lines.append(f"sum = sum * 31 + strlen({names}[p % {count}]) + (uint64_t){names}[sum % {count}][0];")
        return lines

    def memory(self):
        r = self.r
        lines = []
        for _ in range(r.randint(2, 5)):
            d, t, size = r.choice(self.arrays)
            others = [a for a in self.arrays if a[1] == t and a[0] != d]
            kind = r.choice(["copy", "part", "shift", "set", "compare", "record"])
            if kind in ("copy", "part", "compare") and others:
                s, _, other = r.choice(others)
                least = min(size, other)
                if kind == "copy":
                    lines.append(f"memcpy({d}, {s}, (p % {least + 1}) * sizeof({d}[0]));")
                elif kind == "part":
                    count = r.randint(1, least)
                    lines.append(f"memcpy({d} + {size - count}, {s} + {r.randint(0, other - count)}, "
                                 f"{count} * sizeof({d}[0]));")
                else:
                    lines.append(f"{{ int c = memcmp({d}, {s}, {least} * sizeof({d}[0])); "
                                 f"sum = sum * 3 + (uint64_t)((c > 0) - (c < 0) + 1); }}")
            elif kind == "shift":
                by = r.randint(1, size - 1)
                way = r.choice([f"{d} + {by}, {d}", f"{d}, {d} + {by}"])
                lines.append(f"memmove({way}, {size - by} * sizeof({d}[0]));")
            elif kind == "record":
                tag, rows = self.name("R"), r.randint(2, 4)
                self.out.append(f"struct {tag} {{ uint32_t a; uint16_t b; uint8_t c[{r.randint(1, 9)}]; uint64_t d; }};")
                self.out.append(f"struct {tag} g_t{tag}[{rows}];\nstruct {tag} g_u{tag};")
                lines.append(f"g_t{tag}[p % {rows}].a += p + 1;\n    g_t{tag}[p % {rows}].d = sum + 7;\n"
                             f"    memcpy(&g_u{tag}, &g_t{tag}[p % {rows}], sizeof g_u{tag});\n"
                             f"    memset(&g_t{tag}[(p + 1) % {rows}], 0, sizeof(struct {tag}));\n"
                             f"    sum += g_u{tag}.a + g_u{tag}.d;")
            else:
                low = r.randint(0, size - 1)
                lines.append(f"memset({d} + {low}, {r.randint(0, 3)}, (p % {size - low + 1}) * sizeof({d}[0]));")
            lines.append(f"sum = sum * 31 + (uint64_t){d}[p % {size}];")
        return lines

    def statics(self):
        r = self.r
        lines = []
        for _ in range(r.randint(2, 4)):
            v = self.name("v")
            kind = r.choice(["counter", "ring", "flag", "cursor", "cache", "text"])
            t = r.choice(TYPES)
            if kind == "counter":
                lines.append(f"static {t} {v}{r.choice(['', f' = {r.randint(1, 99)}'])};\n"
                             f"    {v} = ({t})({v} + p + 1);\n    sum = sum * 31 + (uint64_t){v};")
            elif kind == "ring":
                size = r.choice([2, 3, 4, 8])
                lines.append(f"static {t} {v}[{size}];\n    static uint32_t {v}_at;\n    {v}[{v}_at] = ({t})(p + sum);\n"
                             f"    {v}_at = ({v}_at + 1) % {size};\n"
                             f"    for (int i = 0; i < {size}; i++) sum = sum * 31 + (uint64_t){v}[i];")
            elif kind == "flag":
                lines.append(f"static int {v};\n    static {t} {v}_x;\n"
                             f"    if (!{v}) {{ {v} = 1; {v}_x = ({t}){r.randint(1, 99)}; }}\n"
                             f"    sum += (uint64_t){v}_x++;")
            elif kind == "cursor":
                a, u, size = r.choice(self.arrays)
                lines.append(f"static {u} *{v};\n    if (!{v} || {v} >= {a} + {size}) {v} = {a};\n"
                             f"    sum = sum * 31 + (uint64_t)*{v}++;")
            elif kind == "cache":
                lines.append(f"static uint32_t {v}_key = 1;\n    static uint64_t {v};\n"
                             f"    if ({v}_key != p % 4) {{ {v}_key = p % 4; {v} = {v} * 5 + p + 1; }}\n"
                             f"    sum += {v};")
            else:
                size = r.choice([8, 16])
                lines.append(f"static char {v}[{size}];\n    unsigned long {v}_n = strlen({v});\n"
                             f"    if ({v}_n == {size - 1}) {{ {v}[0] = 0; {v}_n = 0; }}\n"
                             f"    {v}[{v}_n] = (char)('a' + p % 26);\n    {v}[{v}_n + 1] = 0;\n"
                             f"    sum = sum * 31 + strlen({v}) + (uint64_t){v}[0];")
        return lines

    def recursion(self):
        r = self.r
        kind = r.choice(["line", "tree", "pair", "over", "halve", "sort"])
        f = self.name("fz_rec")
        a, t, size = r.choice(self.arrays)
        if kind == "line":
            self.helpers.append(f"uint64_t {f}(uint32_t depth, uint64_t x)\n{{\n"
                                f"    if (depth == 0 || depth > 9) return x;\n"
                                f"    uint64_t y = {f}(depth - 1, x * 3 + depth);\n    return y + (depth & {r.randint(1, 7)});\n}}")
            return [f"sum += {f}(p % 10, p + {r.randint(1, 9)});"]
        if kind == "tree":
            self.helpers.append(f"uint64_t {f}(int32_t n)\n{{\n    if (n < 2 || n > 12) return (uint64_t)(uint32_t)n;\n"
                                f"    return {f}(n - 1) * {r.choice([1, 3, 31])} + {f}(n - 2);\n}}")
            return [f"sum += {f}((int32_t)(p % 13));"]
        if kind == "pair":
            g = self.name("fz_rec")
            self.helpers.append(f"uint64_t {g}(uint32_t n, uint64_t x);\n"
                                f"uint64_t {f}(uint32_t n, uint64_t x)\n{{\n    if (n == 0 || n > 20) return x;\n"
                                f"    return {g}(n - 1, x + n);\n}}\n"
                                f"uint64_t {g}(uint32_t n, uint64_t x)\n{{\n    if (n == 0 || n > 20) return ~x;\n"
                                f"    return {f}(n - 1, x * 7);\n}}")
            return [f"sum += {f}(p % 21, sum + 1);"]
        if kind == "over":
            self.helpers.append(f"uint64_t {f}(uint32_t i)\n{{\n    if (i >= {size}) return 1;\n"
                                f"    uint64_t rest = {f}(i + 1);\n    return rest * 31 + (uint64_t){a}[i];\n}}")
            return [f"sum += {f}(p % {size + 1});"]
        if kind == "halve":
            self.helpers.append(f"uint64_t {f}(int64_t low, int64_t high)\n{{\n"
                                f"    if (low < 0 || high > {size} || low >= high) return 0;\n"
                                f"    if (high - low == 1) return (uint64_t){a}[low];\n"
                                f"    int64_t mid = low + (high - low) / 2;\n"
                                f"    return {f}(low, mid) * 3 + {f}(mid, high);\n}}")
            return [f"sum += {f}(p % {size}, {size});"]
        self.helpers.append(f"void {f}(int64_t low, int64_t high)\n{{\n    if (low < 0 || high >= {size} || low >= high) return;\n"
                            f"    {t} pivot = {a}[high];\n    int64_t at = low;\n"
                            f"    for (int64_t i = low; i < high; i++)\n"
                            f"        if ({a}[i] < pivot) {{ {t} x = {a}[i]; {a}[i] = {a}[at]; {a}[at] = x; at++; }}\n"
                            f"    {a}[high] = {a}[at];\n    {a}[at] = pivot;\n"
                            f"    {f}(low, at - 1);\n    {f}(at + 1, high);\n}}")
        return [f"{a}[p % {size}] = ({t})(p * 37);", f"{f}(0, {size - 1});",
                f"for (int i = 0; i < {size}; i++) sum = sum * 31 + (uint64_t){a}[i];"]

    def operations(self):
        r = self.r
        names = []
        for _ in range(r.randint(2, 5)):
            f = self.name("fz_op")
            body = r.choice(["a + b", "a - b", "a * 31 + b", "a ^ (b >> 3)", "a < b ? a : b", "b ? a % b : a",
                             "(a << (b & 7)) | 1"])
            extra = ""
            if r.random() < 0.3:
                a, t, size = r.choice(self.arrays)
                extra = f"    {a}[b % {size}] = ({t})a;\n"
            self.helpers.append(f"uint64_t {f}(uint64_t a, uint64_t b)\n{{\n{extra}    return {body};\n}}")
            names.append(f)
        return names

    def table(self):
        r = self.r
        names, count = self.operations(), r.randint(2, 5)
        listed = ", ".join(r.choice(names) for _ in range(count))
        kind = r.choice(["table", "const table", "variable", "record", "argument", "chosen"])
        table = self.name("g_ops")
        if kind in ("table", "const table"):
            self.out.append(f"__OPS__ {'const ' if kind == 'const table' else ''}fz_fn {table}[{count}] = {{{listed}}};")
            lines = [f"sum += {table}[p % {count}](sum + p, {r.randint(1, 9)});"]
            if kind == "table":
                lines.append(f"{table}[(p + 1) % {count}] = {table}[p % {count}];")
            return lines + [f"for (int i = 0; i < {count}; i++) sum = {table}[i](sum, (uint64_t)i + p);"]
        if kind == "variable":
            self.out.append(f"__OPS__ fz_fn {table} = {names[0]};")
            return [f"if (p & 1) {table} = {names[-1]};", f"sum += {table}(p, sum + 3);",
                    f"if ({table} == {names[0]}) sum += 17;", f"{table} = {r.choice(names)};"]
        if kind == "record":
            rows = ", ".join(f'{{"{r.choice(LITERALS)}", {r.choice(names)}, {r.randint(1, 99)}}}' for _ in range(count))
            self.out.append(f"struct {table}_t {{ const char *name; fz_fn run; uint32_t value; }};")
            self.out.append(f"__OPS__ struct {table}_t {table}[{count}] = {{{rows}}};")
            return [f"for (int i = 0; i < {count}; i++)\n        if (strcmp({table}[i].name, {table}[p % {count}].name) == 0)\n"
                    f"            sum += {table}[i].run(sum + i, {table}[i].value);",
                    f"{table}[p % {count}].value += 1;"]
        if kind == "argument":
            f = self.name("fzx_apply")
            a, t, size = r.choice(self.arrays)
            self.helpers.append(f"uint64_t {f}(fz_fn run, uint64_t x)\n{{\n"
                                f"    for (int i = 0; i < {size}; i++) x = run(x, (uint64_t){a}[i]);\n    return x;\n}}")
            return [f"sum += {f}({names[0]}, p);", f"sum += {f}(p & 1 ? {names[0]} : {names[-1]}, sum);"]
        return [f"fz_fn run = {names[0]};", f"if (p > 4) run = {names[-1]};", "else if (p > 2) run = 0;",
                "if (run) sum += run(p, 11);"]

    def variadic(self):
        r = self.r
        kind = r.choice(["count", "count", "kinds", "format"])
        f = self.name("fzx_var")
        if kind == "count":
            t = r.choice(["int", "long", "uint32_t", "uint64_t"])
            next_ = {"int": "fz_int", "long": "fz_long", "uint32_t": "fz_uint", "uint64_t": "fz_ulong"}[t]
            self.helpers.append(f"uint64_t {f}(uint32_t n, ...)\n{{\n    fz_va ap;\n    fz_start(ap, n);\n"
                                f"    uint64_t x = 0;\n    for (uint32_t i = 0; i < n; i++) x = x * 31 + (uint64_t){next_}(ap);\n"
                                f"    fz_stop(ap);\n    return x;\n}}")
            lines = []
            for _ in range(2):
                count = r.randint(0, 9)
                args = "".join(f", ({t})(p + {r.randint(0, 99)})" for _ in range(count))
                lines.append(f"sum += {f}({count}{args});")
            return lines
        if kind == "kinds":
            s, _ = r.choice(self.texts)
            self.helpers.append(f"uint64_t {f}(const char *kinds, ...)\n{{\n    fz_va ap;\n    fz_start(ap, kinds);\n"
                                f"    uint64_t x = 0;\n    for (; *kinds; kinds++) {{\n"
                                f"        if (*kinds == 'i') x = x * 31 + (uint64_t)fz_int(ap);\n"
                                f"        else if (*kinds == 'l') x = x * 7 + (uint64_t)fz_long(ap);\n"
                                f"        else x = x * 3 + strlen(fz_text(ap));\n    }}\n"
                                f"    fz_stop(ap);\n    return x;\n}}")
            letters = "".join(r.choice("ils") for _ in range(r.randint(1, 8)))
            args = "".join({"i": f", (int)p - {r.randint(0, 9)}", "l": ", (long)sum", "s": f", {s}"}[c] for c in letters)
            return [f'sum += {f}("{letters}"{args});']
        d, size = r.choice(self.texts)
        self.helpers.append(f"int {f}(const char *format, ...)\n{{\n    fz_va ap;\n    fz_start(ap, format);\n"
                            f"    int n = vsnprintf({d}, {size}, format, ap);\n    fz_stop(ap);\n    return n;\n}}")
        return [f'sum += (uint64_t){f}("%d/%u", (int)p, p + 1u);', f'sum += (uint64_t){f}("%d%d%d%d%d%d%d", 1, 2, 3, 4, 5, (int)p, 7);']

    def program(self):
        self.data()
        kinds = [self.text, self.memory, self.statics, self.recursion, self.table, self.variadic]
        functions = []
        count = self.r.randint(5, 9)
        for n in range(2, count + 2):
            lines = ["uint64_t sum = p;", *self.r.choice(kinds)(), "return sum;"]
            functions.append(f"uint64_t func_{n}(uint32_t p)\n{{\n" + "".join(f"    {x}\n" for x in lines) + "}")
        results = [f"uint64_t g_r{n};" for n in range(2, count + 2)]
        calls = "".join(f"    g_r{n} = func_{n}({self.r.randint(0, 9)});\n" for n in range(2, count + 2))
        calls += "".join(f"    g_r{n} += func_{n}({self.r.randint(0, 99)});\n" for n in range(2, count + 2))
        # A table of functions is declared after the functions that are in it.
        tables = [x.replace("__OPS__ ", "") for x in self.out if x.startswith("__OPS__")]
        data = [x for x in self.out if not x.startswith("__OPS__")]
        protos = [h.split("\n{")[0] + ";" for h in self.helpers]
        return "\n".join(data + results + protos + tables + self.helpers + functions
                         + [f"void func_1(void)\n{{\n{calls}}}"]) + "\n"


def source(seed):
    """The program's text, before preprocessing."""
    return Library(seed).program()
