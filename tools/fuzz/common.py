"""Programs made of the code that real programs are full of: records, tiny functions, constants, work on texts, plain
loops over arrays, pointers that may be null, constant tables, signed arithmetic and bit idioms, arrays of several
dimensions, large frames, recursion and goto. A program has one of these kinds, its seed says which, so that what
fails can be counted by kind.

Every program has a defined meaning: indices are reduced to their arrays, signed values are kept small enough not to
overflow, loops and recursion are bounded, and what main() cannot call with arguments at random is named fzx_."""
import gaps

KINDS = ["records", "tiny", "constants", "texts", "loops", "pointers", "data", "arithmetic", "frames"]
WHOLE = gaps.WHOLE


class Common(gaps.Gaps):
    def __init__(self, seed):
        super().__init__(seed)
        self.r.seed(f"common {seed}")
        self.kind = KINDS[seed % len(KINDS)]
        self.calls = []         # expressions that give a number, for the bodies to choose from

    def constant(self, t):
        bits = int(t.split("int")[1].split("_")[0])
        top = 1 << bits
        v = self.r.choice([0, 1, 2, 7, 100, top // 2 - 1, top // 2, top // 2 + 1, top - 100, top - 1,
                           self.r.randrange(top), self.r.randrange(top)])
        return f"({t}){v}{'ULL' if bits == 64 else 'U'}"

    def helper(self, text):
        self.helpers.append(text)

    def some(self):
        r = self.r
        return [f"sum = sum * 31 + (uint64_t){r.choice(self.calls)()};" for _ in range(r.randint(3, 6))]

    def index(self, n):
        return self.r.choice([f"p % {n}", f"(p + {self.r.randint(1, 9)}) % {n}", f"(uint32_t)sum % {n}",
                              str(self.r.randrange(n))])

    # ---- records: fields of several widths, arrays of them, pointers, lists, by value

    def records_data(self):
        r = self.r
        for _ in range(r.randint(1, 2)):
            tag, n = self.name("S"), r.choice([3, 4, 5, 8])
            fields = [(r.choice(WHOLE), f"f{i}") for i in range(r.randint(2, 6))]
            self.head.append(f"struct {tag} {{ {' '.join(f'{t} {f};' for t, f in fields)} struct {tag} *next; }};")
            table = f"g_{tag.lower()}"
            links = [r.choice([f"&{table}[{(i + 1) % n}]", f"&{table}[{r.randrange(n)}]", "0"]) for i in range(n)]
            links[-1] = "0"
            links = [x if x == "0" or int(x.split("[")[1][:-1]) > i else "0" for i, x in enumerate(links)]
            rows = ", ".join("{" + ", ".join(self.constant(t) for t, _ in fields) + f", {links[i]}}}" for i in range(n))
            self.out.append(f"struct {tag} {table}[{n}] = {{{rows}}};")
            total = lambda s: " + ".join(f"(uint64_t){s}{f} * {k + 2}" for k, (_, f) in enumerate(fields))
            t, f = r.choice(fields)
            u, g = r.choice(fields)
            get, put, make, take, walk, find, ptr, copy = (self.name(x) for x in (
                "fz_get", "fz_put", "fz_make", "fzx_take", "fzx_walk", "fz_find", "fz_at", "fzx_copy"))
            self.helper(f"{t} {get}(uint32_t i)\n{{\n    return {table}[i % {n}].{f};\n}}")
            self.helper(f"void {put}(uint32_t i, {u} v)\n{{\n    {table}[i % {n}].{g} = v;\n}}")
            self.helper(f"struct {tag} {make}(uint32_t i)\n{{\n    struct {tag} s = {table}[i % {n}];\n"
                        f"    s.{f} = ({t})((uint64_t)s.{f} + 1);\n    s.next = 0;\n    return s;\n}}")
            self.helper(f"uint64_t {take}(struct {tag} s, uint64_t k)\n{{\n    return {total('s.')} + k;\n}}")
            self.helper(f"uint64_t {walk}(const struct {tag} *s)\n{{\n    uint64_t sum = 0;\n"
                        f"    for (int i = 0; s && i < 9; s = s->next, i++)\n        sum = sum * 31 + {total('s->')};\n"
                        f"    return sum;\n}}")
            self.helper(f"int {find}({t} v)\n{{\n    for (int i = 0; i < {n}; i++)\n"
                        f"        if ({table}[i].{f} == v)\n            return i;\n    return -1;\n}}")
            self.helper(f"struct {tag} *{ptr}(uint32_t i)\n{{\n    return &{table}[i % {n}];\n}}")
            self.helper(f"void {copy}(struct {tag} *to, const struct {tag} *from)\n{{\n    *to = *from;\n}}")
            self.calls += [
                lambda get=get, n=n: f"{get}({self.index(n)})",
                lambda put=put, get=get, u=u, n=n: f"({put}({self.index(n)}, ({u})sum), {get}({self.index(n)}))",
                lambda take=take, make=make, n=n: f"{take}({make}({self.index(n)}), p)",
                lambda make=make, f=f, n=n: f"{make}({self.index(n)}).{f}",
                lambda walk=walk, table=table, n=n: f"{walk}(&{table}[{self.index(n)}])",
                lambda find=find, table=table, f=f, n=n: f"{find}({table}[{self.index(n)}].{f})",
                lambda ptr=ptr, f=f, n=n: f"{ptr}({self.index(n)})->{f}",
                lambda copy=copy, table=table, walk=walk, n=n:
                    f"({copy}(&{table}[{self.r.randrange(n - 1)}], &{table}[{n - 1}]), {walk}({table}))",
            ]

    def records(self):
        return self.some()

    # ---- tiny functions

    def tiny_data(self):
        r = self.r
        cells = []
        for n in range(r.randint(3, 6)):
            t = r.choice(WHOLE)
            self.out.append(f"{t} g_v{n} = {self.constant(t)};")
            cells.append((f"g_v{n}", t))
        made = []       # (name, result, parameter types)
        for _ in range(r.randint(10, 16)):
            kind = r.choice(["get", "set", "address", "constant", "wrap", "swap", "predicate", "max", "clamp", "both",
                             "not", "add"] if made else ["get", "set", "constant", "predicate", "max"])
            f, t = self.name("fz_t"), r.choice(WHOLE)
            cell, u = r.choice(cells)
            if kind == "get":
                t, args, body = u, [], f"return {cell};"
            elif kind == "set":
                t, args, body = "void", [u], f"{cell} = a0;"
            elif kind == "address":
                t, args, body = f"{u} *", [], f"return &{cell};"
            elif kind == "constant":
                args, body = [], f"return {self.constant(t)};"
            elif kind == "predicate":
                x = r.choice(WHOLE)
                op = r.choice(["==", "!=", "<", ">", "<=", ">="])
                t, args = r.choice(["int", "uint8_t", "_Bool"]), [x]
                body = f"return a0 {op} {r.choice([self.constant(x), f'({x}){cell}'])};"
            elif kind == "max":
                args = [t, t]
                body = f"return a0 {r.choice('<>')} a1 ? a0 : a1;"
            elif kind == "clamp":
                low, high = sorted([r.randint(0, 50), r.randint(50, 120)])
                args, body = [t], f"return a0 < {low} ? ({t}){low} : a0 > {high} ? ({t}){high} : a0;"
            else:
                g, v, more = r.choice([m for m in made if m[1] not in ("void",) and "*" not in m[1]] or
                                      [("fz_none", "int", [])])
                if g == "fz_none":
                    args, body = [], f"return {self.constant(t)};"
                else:
                    params = [f"a{i}" for i in range(len(more))]
                    call = f"{g}({', '.join(params)})"
                    if kind == "wrap":
                        t, args, body = r.choice([v, t]), more, f"return ({r.choice([v, t])}){call};"
                    elif kind == "swap":
                        args = [t, r.choice(WHOLE)]
                        passed = ", ".join(f"({x})a{(i + 1) % 2}" for i, x in enumerate(more))
                        t, body = v, f"return {g}({passed});"
                    elif kind == "both":
                        args, body = more, f"{t} x = ({t}){call};\n    {cell} = ({u})x;\n    return x;"
                    elif kind == "not":
                        t, args, body = "int", more, f"return !{call};"
                    else:
                        args, body = more, f"return ({t})((uint64_t){call} + {r.randint(1, 99)});"
            params = ", ".join(f"{x} a{i}" for i, x in enumerate(args)) or "void"
            self.helper(f"{t} {f}({params})\n{{\n    {body}\n}}")
            made.append((f, t, args))

        def call(m):
            f, t, args = m
            passed = ", ".join(self.r.choice([f"({x})p", f"({x})sum", self.constant(x)]) for x in args)
            text = f"{f}({passed})"
            if t == "void":
                return f"({text}, p)"
            return f"*{text}" if "*" in t else text
        self.calls = [lambda m=m: call(m) for m in made]

    def tiny(self):
        r = self.r
        return [f"sum = sum * 31 + (uint64_t){r.choice(self.calls)()};" for _ in range(r.randint(5, 10))]

    # ---- constants stored and returned

    def constants_data(self):
        r = self.r
        for n in range(r.randint(4, 7)):
            t, f = r.choice(WHOLE), self.name("fz_c")
            kind = r.choice(["cell", "array", "row", "return", "either", "struct", "switch", "through", "compare"])
            if kind == "cell":
                self.out.append(f"{t} g_c{n};")
                self.helper(f"{t} {f}(void)\n{{\n    g_c{n} = {self.constant(t)};\n    return g_c{n};\n}}")
                self.calls.append(lambda f=f: f"{f}()")
            elif kind in ("array", "row"):
                length = r.choice([2, 3, 4, 8, 9, 16])
                self.out.append(f"{t} g_c{n}[{length}];")
                if kind == "array":     # neighbours written at once
                    start = r.randrange(length)
                    lines = "".join(f"    g_c{n}[{i}] = {self.constant(t)};\n"
                                    for i in range(start, min(length, start + r.randint(2, 8))))
                else:
                    value = self.constant(t)
                    lines = f"    for (int i = 0; i < {length}; i++)\n        g_c{n}[i] = {value};\n"
                self.helper(f"{t} {f}(uint32_t i)\n{{\n{lines}    return g_c{n}[i % {length}];\n}}")
                self.calls.append(lambda f=f, length=length: f"{f}({self.index(length)})")
            elif kind == "return":
                self.helper(f"{t} {f}(void)\n{{\n    return {self.constant(t)};\n}}")
                self.calls.append(lambda f=f: f"{f}()")
            elif kind == "either":
                self.helper(f"{t} {f}(uint32_t c)\n{{\n    return c & 1 ? {self.constant(t)} : {self.constant(t)};\n}}")
                self.calls.append(lambda f=f: f"{f}(p)")
            elif kind == "struct":
                tag = self.name("C")
                fields = [r.choice(WHOLE) for _ in range(r.randint(2, 5))]
                self.head.append(f"struct {tag} {{ {' '.join(f'{x} f{i};' for i, x in enumerate(fields))} }};")
                self.out.append(f"struct {tag} g_c{n};")
                stores = "".join(f"    s->f{i} = {self.constant(x)};\n" for i, x in enumerate(fields))
                total = " + ".join(f"(uint64_t)g_c{n}.f{i} * {i + 3}" for i in range(len(fields)))
                self.helper(f"void fzx_{f}(struct {tag} *s)\n{{\n{stores}}}")
                self.helper(f"uint64_t {f}(void)\n{{\n    fzx_{f}(&g_c{n});\n    return {total};\n}}")
                self.calls.append(lambda f=f: f"{f}()")
            elif kind == "switch":
                cases = "".join(f"    case {k}: return {self.constant(t)};\n" for k in range(r.randint(2, 9)))
                self.helper(f"{t} {f}(uint32_t c)\n{{\n    switch (c % 10) {{\n{cases}    default: return {self.constant(t)};\n"
                            f"    }}\n}}")
                self.calls.append(lambda f=f: f"{f}({self.index(12)})")
            elif kind == "through":
                self.helper(f"void fzx_{f}({t} *to)\n{{\n    *to = {self.constant(t)};\n}}")
                self.helper(f"{t} {f}(void)\n{{\n    {t} a, b = {self.constant(t)};\n    fzx_{f}(&a);\n"
                            f"    return ({t})(a ^ b);\n}}")
                self.calls.append(lambda f=f: f"{f}()")
            else:
                value = self.constant(t)
                op = r.choice(["==", "!=", "<", ">", "<=", ">="])
                self.helper(f"int {f}({t} v)\n{{\n    return v {op} {value};\n}}")
                self.calls.append(lambda f=f, value=value, t=t:
                                  f"{f}({self.r.choice([value, f'({t})((uint64_t){value} + 1)', f'({t})((uint64_t){value} - 1)', f'({t})p'])})")

    def constants(self):
        return self.some()

    # ---- texts and bytes

    def texts_data(self):
        r = self.r
        words = ["", "a", "Hello, World", "  42 apples", "-317", "0x1fA9", "aaaaaaab", "Mixed CASE text", "12,34,56", "z"]
        names = []
        for n in range(r.randint(2, 4)):
            size = r.choice([16, 16, 24, 32])
            self.out.append(f'char g_t{n}[{size}] = "{r.choice([w for w in words if len(w) < size])}";')
            names.append((f"g_t{n}", size))
        a, size = r.choice(names)
        b, other = r.choice(names)
        texts = {
            "length": "uint64_t F(const char *s)\n{\n    const char *e = s;\n    while (*e)\n        e++;\n"
                      "    return e - s;\n}",
            "compare": "int F(const char *a, const char *b)\n{\n    while (*a && *a == *b) {\n        a++;\n"
                       "        b++;\n    }\n    return (unsigned char)*a - (unsigned char)*b;\n}",
            "number": "int F(const char *s)\n{\n    int value = 0, sign = 1;\n    while (*s == ' ')\n        s++;\n"
                      "    if (*s == '-') {\n        sign = -1;\n        s++;\n    }\n"
                      "    for (int i = 0; i < 8 && *s >= '0' && *s <= '9'; i++, s++)\n"
                      "        value = value * 10 + (*s - '0');\n    return sign * value;\n}",
            "hex": "uint32_t F(const char *s)\n{\n    uint32_t value = 0;\n    for (; *s; s++) {\n        int d;\n"
                   "        if (*s >= '0' && *s <= '9')\n            d = *s - '0';\n"
                   "        else if (*s >= 'a' && *s <= 'f')\n            d = *s - 'a' + 10;\n"
                   "        else if (*s >= 'A' && *s <= 'F')\n            d = *s - 'A' + 10;\n"
                   "        else\n            continue;\n        value = value << 4 | d;\n    }\n    return value;\n}",
            "upper": "void F(char *s)\n{\n    for (; *s; s++)\n        if (*s >= 'a' && *s <= 'z')\n            *s -= 32;\n}",
            "lower": "void F(char *s)\n{\n    for (int i = 0; s[i] != 0; i++)\n        if (s[i] >= 'A' && s[i] <= 'Z')\n"
                     "            s[i] = s[i] + ('a' - 'A');\n}",
            "count": "int F(const char *s, char c)\n{\n    int n = 0;\n    while (*s)\n        n += *s++ == c;\n"
                     "    return n;\n}",
            "find": "const char *F(const char *s, char c)\n{\n    for (; *s; s++)\n        if (*s == c)\n"
                    "            return s;\n    return 0;\n}",
            "copy": "char *F(char *to, const char *from, uint64_t room)\n{\n    uint64_t i = 0;\n"
                    "    for (; i + 1 < room && from[i]; i++)\n        to[i] = from[i];\n    to[i] = 0;\n    return to;\n}",
            "reverse": "void F(char *s)\n{\n    int n = 0;\n    while (s[n])\n        n++;\n"
                       "    for (int i = 0, j = n - 1; i < j; i++, j--) {\n        char c = s[i];\n        s[i] = s[j];\n"
                       "        s[j] = c;\n    }\n}",
            "hash": "uint32_t F(const char *s)\n{\n    uint32_t h = 2166136261u;\n    while (*s)\n"
                    "        h = (h ^ (unsigned char)*s++) * 16777619u;\n    return h;\n}",
            "digits": "int F(char *to, uint32_t v)\n{\n    char back[12];\n    int n = 0;\n    do {\n"
                      "        back[n++] = '0' + v % 10;\n        v /= 10;\n    } while (v);\n"
                      "    for (int i = 0; i < n; i++)\n        to[i] = back[n - 1 - i];\n    to[n] = 0;\n    return n;\n}",
            "prefix": "_Bool F(const char *s, const char *p)\n{\n    while (*p)\n        if (*s++ != *p++)\n"
                      "            return 0;\n    return 1;\n}",
        }
        total = self.name("fz_total")
        self.helper(f"uint64_t {total}(void)\n{{\n    uint64_t h = 0;\n" + "".join(
            f"    for (int i = 0; i < {s}; i++)\n        h = h * 31 + (unsigned char){x}[i];\n" for x, s in names)
            + "    return h;\n}")
        for kind in r.sample(sorted(texts), r.randint(5, 8)):
            f = "fzx_" + self.name(kind)
            self.helper(texts[kind].replace("F(", f + "(", 1))
            x, s = r.choice(names)
            y, _ = r.choice([p for p in names])
            start = lambda s=s: self.r.choice(["0", "0", "p % 4", str(self.r.randrange(4))])
            if kind in ("length", "number", "hex", "hash"):
                use = lambda f=f, x=x, start=start: f"{f}({x} + {start()})"
            elif kind in ("upper", "lower", "reverse"):
                use = lambda f=f, x=x, start=start, total=total: f"({f}({x} + {start()}), {total}())"
            elif kind == "compare":
                use = lambda f=f, x=x, y=y, start=start: f"{f}({x} + {start()}, {y})"
            elif kind == "prefix":
                use = lambda f=f, x=x, y=y, start=start: f"{f}({x} + {start()}, {y} + {start()})"
            elif kind == "count":
                use = lambda f=f, x=x: f"{f}({x}, {x}[{self.index(8)}])"
            elif kind == "find":
                length = "fzx_" + self.name("length")
                self.helper(texts["length"].replace("F(", length + "(", 1))
                use = (lambda f=f, x=x, y=y, length=length:
                       f"({f}({x}, {y}[{self.index(8)}]) ? {length}({f}({x}, {y}[{self.index(8)}]) ?: \"\") : 99)")
                wrap = "fz_" + self.name("found")
                self.helper(f"uint64_t {wrap}(uint32_t i)\n{{\n    const char *at = {f}({x}, {y}[i % 8]);\n"
                            f"    return at ? (uint64_t)(at - {x}) : 99;\n}}")
                use = lambda wrap=wrap: f"{wrap}({self.index(9)})"
            elif kind == "copy":
                use = lambda f=f, x=x, y=y, s=s, total=total, start=start: \
                    f"({f}({x}, {y} + {start()}, {self.r.choice([s, s, 1, 5])}), {total}())" if x != y else f"{total}()"
            else:
                use = lambda f=f, x=x, total=total: f"({f}({x}, p * {self.r.choice([1, 1000, 123456789])}u), {total}())"
            self.calls.append(use)

    def texts(self):
        return self.some()

    # ---- plain loops over n elements

    def loops_data(self):
        r = self.r
        t = r.choice(WHOLE)
        n = r.choice([7, 16, 32, 64, 100, 257])
        for x in "abc":
            self.out.append(f"{t} g_{x}[{n}];")
        step = r.randint(1, 9)
        self.helper(f"void fz_start(uint32_t s)\n{{\n    for (int i = 0; i < {n}; i++) {{\n"
                    f"        g_a[i] = ({t})(i * {step}u + s);\n        g_b[i] = ({t})(s - i);\n        g_c[i] = 0;\n    }}\n}}")
        total = self.name("fz_total")
        self.helper(f"uint64_t {total}(void)\n{{\n    uint64_t h = 0;\n    for (int i = 0; i < {n}; i++)\n"
                    f"        h = h * 31 + (uint64_t)g_a[i] + (uint64_t)g_b[i] * 7 + (uint64_t)g_c[i] * 13;\n    return h;\n}}")
        loops = {
            "sum": "uint64_t F(const T *a, uint32_t n)\n{\n    uint64_t s = 0;\n    for (uint32_t i = 0; i < n; i++)\n"
                   "        s += (uint64_t)a[i];\n    return s;\n}",
            "narrow_sum": "T F(const T *a, int n)\n{\n    T s = 0;\n    for (int i = 0; i < n; i++)\n        s = (T)((uint64_t)s + (uint64_t)a[i]);\n"
                          "    return s;\n}",
            "search": "int F(const T *a, int n, T v)\n{\n    for (int i = 0; i < n; i++)\n        if (a[i] == v)\n"
                      "            return i;\n    return -1;\n}",
            "max": "T F(const T *a, uint64_t n)\n{\n    T best = a[0];\n    for (uint64_t i = 1; i < n; i++)\n"
                   "        if (a[i] > best)\n            best = a[i];\n    return best;\n}",
            "count": "uint32_t F(const T *a, uint32_t n, T v)\n{\n    uint32_t c = 0;\n    for (uint32_t i = 0; i < n; i++)\n"
                     "        c += a[i] < v;\n    return c;\n}",
            "fill": "void F(T *a, int n, T v)\n{\n    for (int i = 0; i < n; i++)\n        a[i] = v;\n}",
            "ramp": "void F(T *a, int n, T v)\n{\n    for (int i = 0; i < n; i++)\n        a[i] = (T)(v + i);\n}",
            "copy": "void F(T *a, const T *b, uint32_t n)\n{\n    for (uint32_t i = 0; i < n; i++)\n        a[i] = b[i];\n}",
            "reverse": "void F(T *a, uint32_t n)\n{\n    for (uint32_t i = 0; i < n / 2; i++) {\n        T x = a[i];\n"
                       "        a[i] = a[n - 1 - i];\n        a[n - 1 - i] = x;\n    }\n}",
            "add": "void F(T *c, const T *a, const T *b, int n)\n{\n    for (int i = 0; i < n; i++)\n"
                   "        c[i] = (T)((uint64_t)a[i] + (uint64_t)b[i]);\n}",
            "dot": "uint64_t F(const T *a, const T *b, long n)\n{\n    uint64_t s = 0;\n    for (long i = 0; i < n; i++)\n"
                   "        s += (uint64_t)a[i] * (uint64_t)b[i];\n    return s;\n}",
            "down": "uint64_t F(const T *a, int n)\n{\n    uint64_t s = 0;\n    for (int i = n - 1; i >= 0; i--)\n"
                    "        s = s * 3 + (uint64_t)a[i];\n    return s;\n}",
            "pointer": "uint64_t F(const T *a, const T *end)\n{\n    uint64_t s = 0;\n    while (a < end)\n"
                       "        s = s * 3 + (uint64_t)*a++;\n    return s;\n}",
            "shift": "void F(T *a, int n)\n{\n    for (int i = 1; i < n; i++)\n        a[i - 1] = a[i];\n}",
        }
        for kind in r.sample(sorted(loops), r.randint(5, 8)):
            f = "fzx_" + self.name(kind)
            self.helper(loops[kind].replace("F(", f + "(", 1).replace("T ", f"{t} ").replace("(T)", f"({t})"))
            x, y, z = r.sample(["g_a", "g_b", "g_c"], 3)
            length = lambda: self.r.choice([f"p % {n + 1}", str(n), f"(uint32_t)sum % {n + 1}", str(self.r.randint(1, n))])
            value = lambda: self.r.choice([f"({t})p", f"{x}[{self.index(n)}]", f"({t}){self.r.randint(0, 120)}"])
            if kind in ("sum", "narrow_sum", "down"):
                use = lambda f=f, x=x, length=length: f"{f}({x}, {length()})"
            elif kind in ("search", "count"):
                use = lambda f=f, x=x, length=length, value=value: f"{f}({x}, {length()}, {value()})"
            elif kind == "max":
                use = lambda f=f, x=x, n=n: f"{f}({x}, 1 + p % {n})"
            elif kind in ("fill", "ramp"):
                use = lambda f=f, x=x, length=length, value=value, total=total: f"({f}({x}, {length()}, {value()}), {total}())"
            elif kind == "copy":
                use = lambda f=f, x=x, y=y, length=length, total=total: f"({f}({x}, {y}, {length()}), {total}())"
            elif kind in ("reverse", "shift"):
                use = lambda f=f, x=x, length=length, total=total: f"({f}({x}, {length()}), {total}())"
            elif kind == "add":
                use = lambda f=f, x=x, y=y, z=z, length=length, total=total: f"({f}({x}, {y}, {z}, {length()}), {total}())"
            elif kind == "dot":
                use = lambda f=f, x=x, y=y, length=length: f"{f}({x}, {y}, {length()})"
            else:
                use = lambda f=f, x=x, length=length: f"{f}({x}, {x} + {length()})"
            self.calls.append(use)

        self.both_ends()
        self.handed()

    def loops(self):
        return ["fz_start(p);", f"sum = sum * 31 + {self.hand}(p);", *self.some()]

    # ---- walks from both ends over an array that comes in as a parameter, its length with it

    def both_ends(self):
        r = self.r
        for size in r.sample([1, 2, 4, 8, 12, 24], 2):
            n = r.choice([7, 16, 32, 64])
            if size <= 8:
                t = f"{r.choice(['uint', 'int'])}{size * 8}_t"
                fields, row = [""], lambda t=t: self.constant(t)
            else:
                tag = self.name("fz_e")
                types = ["uint32_t"] * 3 if size == 12 else ["uint64_t", "uint64_t", "uint32_t", "uint32_t"]
                fields = [f".f{i}" for i in range(len(types))]
                self.head.append(f"struct {tag} {{ {' '.join(f'{x} {f[1:]};' for x, f in zip(types, fields))} }};")
                t, row = f"struct {tag}", lambda types=types: "{" + ", ".join(self.constant(x) for x in types) + "}"
            a, b, total = self.name("g_m"), self.name("g_w"), self.name("fz_total")
            self.out.append(f"{t} {a}[{n}] = {{{', '.join(row() for _ in range(n))}}};")
            self.out.append(f"{t} {b}[{n}];")
            summed = " + ".join(f"(uint64_t){a}[i]{f} * {k + 1} + (uint64_t){b}[i]{f} * {k + 7}" for k, f in enumerate(fields))
            self.helper(f"uint64_t {total}(void)\n{{\n    uint64_t h = 0;\n    for (int i = 0; i < {n}; i++)\n"
                        f"        h = h * 31 + {summed};\n    return h;\n}}")
            for kind in ["reverse", *r.sample(["meet", "copy", "fold", "halves", "down", "add"], 2)]:
                if kind == "add" and size > 8:
                    kind = "fold"
                c = r.choice(["unsigned long", "unsigned long", "uint32_t", "int"])
                f, g = r.choice(fields), r.choice(fields)
                swap = f"{t} x = a[i];\n        a[i] = a[{{j}}];\n        a[{{j}}] = x;"
                text = {
                    "reverse": f"void F({t} *a, {c} n)\n{{\n    for ({c} i = 0; i < n / 2; i++) {{\n        "
                               f"{swap.format(j='n - 1 - i')}\n    }}\n}}",
                    "meet": f"void F({t} *a, {c} n)\n{{\n    {c} i = 0, j = n;\n    while (i + 1 < j) {{\n        j--;\n"
                            f"        {swap.format(j='j')}\n        i++;\n    }}\n}}",
                    "copy": f"void F({t} *to, const {t} *a, {c} n)\n{{\n    for ({c} i = 0; i < n; i++)\n"
                            f"        to[i] = a[n - 1 - i];\n}}",
                    "fold": f"uint64_t F(const {t} *a, {c} n)\n{{\n    uint64_t s = 0;\n    for ({c} i = 0; i < n; i++)\n"
                            f"        s = s * 31 + (uint64_t)a[i]{f} + (uint64_t)a[n - 1 - i]{g} * 7;\n    return s;\n}}",
                    "halves": f"uint64_t F(const {t} *a, {c} n)\n{{\n    uint64_t s = 0;\n    for ({c} i = 0; i < n / 2; i++)\n"
                              f"        s += (uint64_t)a[i]{f} ^ (uint64_t)a[n - 1 - i]{f};\n    return s;\n}}",
                    "down": f"uint64_t F(const {t} *a, {c} n)\n{{\n    uint64_t s = 0;\n    for ({c} i = n; i > 0; i--)\n"
                            f"        s = s * 3 + (uint64_t)a[i - 1]{f} + (uint64_t)a[n - i]{g};\n    return s;\n}}",
                    "add": f"void F({t} *a, {c} n)\n{{\n    for ({c} i = 0; i < n / 2; i++)\n"
                           f"        a[i] = ({t})((uint64_t)a[i] + (uint64_t)a[n - 1 - i]);\n}}",
                }[kind]
                walk = "fzx_" + self.name(kind)
                self.helper(text.replace("F(", walk + "(", 1))
                length = lambda n=n: self.r.choice([f"p % {n + 1}", str(n), f"(uint32_t)sum % {n + 1}",
                                                    str(self.r.randint(2, n))])
                if kind in ("fold", "halves", "down"):
                    use = lambda walk=walk, a=a, length=length: f"{walk}({a}, {length()})"
                elif kind == "copy":
                    use = lambda walk=walk, a=a, b=b, length=length, total=total: f"({walk}({b}, {a}, {length()}), {total}())"
                else:
                    use = lambda walk=walk, a=a, length=length, total=total: f"({walk}({a}, {length()}), {total}())"
                self.calls.append(use)

    # ---- indexes that one function hands to another: counted from both ends, below zero from a pointer into the middle,
    # through a structure or an array of indexes, and some that come out right only in the width they are computed in

    def handed(self):
        r = self.r
        t, n = r.choice(WHOLE), r.choice([8, 16, 32, 64])
        u = r.choice(["uint32_t", "uint32_t", "unsigned long", "int", "long", "uint16_t", "uint8_t"])
        s = r.choice(["int", "int", "long", "short", "signed char"])
        w = r.choice(["uint32_t", "uint32_t", "uint16_t", "uint8_t"])
        a, order, offsets, box = (self.name(x) for x in ("g_h", "g_ix", "g_off", "g_box"))
        tag, pair = self.name("fz_x"), self.name("fz_two")
        self.out.append(f"{t} {a}[{n}] = {{{', '.join(self.constant(t) for _ in range(n))}}};")
        self.out.append(f"uint32_t {order}[{n}];")
        self.out.append(f"int32_t {offsets}[{n}];")
        self.head.append(f"struct {tag} {{ uint32_t from; int32_t back; uint16_t near; uint8_t round; int8_t down; "
                         f"uint64_t far; }};")
        self.head.append(f"struct {pair} {{ uint32_t from; uint32_t to; }};")
        self.out.append(f"struct {tag} {box};")
        f = {x: "fzx_" + self.name(x) for x in (
            "get", "put", "mirror", "turn", "mid_get", "mid_put", "below", "spread", "back", "less", "next", "wrapped",
            "fill", "use", "ends", "between", "order", "gather", "scatter", "shifts", "pick")}
        k = r.randint(1, 7)
        for text in [
            f"{t} {f['get']}(const {t} *a, {u} i)\n{{\n    return a[i];\n}}",
            f"void {f['put']}({t} *a, {u} i, {t} v)\n{{\n    a[i] = v;\n}}",
            f"{u} {f['mirror']}({u} i, {u} n)\n{{\n    return ({u})(n - 1 - i);\n}}",
            f"void {f['turn']}({t} *a, {u} n)\n{{\n    for ({u} i = 0; i < n / 2; i++) {{\n"
            f"        {t} x = {f['get']}(a, {f['mirror']}(i, n));\n"
            f"        {f['put']}(a, {f['mirror']}(i, n), {f['get']}(a, i));\n        {f['put']}(a, i, x);\n    }}\n}}",
            f"{t} {f['mid_get']}(const {t} *mid, {s} i)\n{{\n    return mid[i];\n}}",
            f"void {f['mid_put']}({t} *mid, {s} i, {t} v)\n{{\n    mid[i] = v;\n}}",
            f"{s} {f['below']}({s} i)\n{{\n    return ({s})(-1 - i);\n}}",
            f"uint64_t {f['spread']}({t} *a, {s} n)\n{{\n    {t} *mid = a + n / 2;\n    uint64_t h = 0;\n"
            f"    for ({s} i = ({s})-(n / 2); i < n / 2; i++) {{\n"
            f"        h = h * 31 + (uint64_t){f['mid_get']}(mid, i);\n"
            f"        {f['mid_put']}(mid, {f['below']}(i), ({t})(h + mid[i]));\n    }}\n    return h;\n}}",
            f"uint32_t {f['back']}(uint32_t i, uint32_t k)\n{{\n    return i - k;\n}}",
            f"uint32_t {f['less']}(uint32_t i)\n{{\n    return i + (uint32_t)-{k};\n}}",
            f"{w} {f['next']}({w} i)\n{{\n    return ({w})(i - {k});\n}}",
            f"uint64_t {f['wrapped']}(const {t} *a, uint32_t i, uint32_t j)\n{{\n"
            f"    uint32_t back = {f['back']}(i, j), less = {f['less']}(i);\n    {w} next = {f['next']}(({w})i);\n"
            f"    return (uint64_t)a[(uint32_t)(back + j)] + (uint64_t)a[(uint32_t)(less + {k}u)] * 3\n"
            f"           + (uint64_t)a[({w})(next + {k})] * 5 + (uint64_t)a[back & {n - 1}u] * 7\n"
            f"           + (uint64_t)a[less % {n}u] * 11 + (uint64_t)a[({w})(next + {k + 2}) % {n}] * 13;\n}}",
            f"void {f['fill']}(struct {tag} *x, uint32_t n, uint32_t k)\n{{\n    x->from = n - 1;\n"
            f"    x->back = -(int32_t)k;\n    x->near = (uint16_t)(k - 1);\n    x->round = (uint8_t)(250u + k);\n"
            f"    x->down = (int8_t)(0u - k);\n    x->far = (uint64_t)0 - k;\n}}",
            f"uint64_t {f['use']}(const {t} *a, const struct {tag} *x, uint32_t n)\n{{\n    const {t} *end = a + n;\n"
            f"    return (uint64_t)a[x->from] + (uint64_t)end[x->back] * 3 + (uint64_t)a[x->near] * 5\n"
            f"           + (uint64_t)a[(uint8_t)(x->round + 6)] * 7 + (uint64_t)end[x->down] * 11\n"
            f"           + (uint64_t)a[(uint64_t)(x->far + n)] * 13;\n}}",
            f"struct {pair} {f['ends']}(uint32_t n, uint32_t k)\n{{\n    struct {pair} two = {{k, n - 1 - k}};\n"
            f"    return two;\n}}",
            f"uint64_t {f['between']}(const {t} *a, uint32_t n, uint32_t k)\n{{\n"
            f"    struct {pair} two = {f['ends']}(n, k);\n    return (uint64_t)a[two.from] * 31 + (uint64_t)a[two.to];\n}}",
            f"void {f['order']}(uint32_t *ix, int32_t *off, uint32_t n)\n{{\n    for (uint32_t i = 0; i < n; i++) {{\n"
            f"        ix[i] = n - 1 - i;\n        off[i] = (int32_t)(i - n / 2);\n    }}\n}}",
            f"uint64_t {f['gather']}(const {t} *a, const uint32_t *ix, {u} n)\n{{\n    uint64_t h = 0;\n"
            f"    for ({u} i = 0; i < n; i++)\n        h = h * 31 + (uint64_t)a[ix[i]];\n    return h;\n}}",
            f"void {f['scatter']}({t} *a, const uint32_t *ix, {u} n)\n{{\n    for ({u} i = 0; i < n; i++)\n"
            f"        a[ix[i]] = ({t})((uint64_t)a[ix[i]] + (uint64_t)i);\n}}",
            f"void {f['shifts']}({t} *a, const int32_t *off, int n)\n{{\n    {t} *mid = a + n / 2;\n"
            f"    for (int i = 0; i + 1 < n; i++)\n        mid[off[i]] = mid[off[i + 1]];\n}}",
            f"uint64_t {f['pick']}(const {t} *mid, const int32_t *off, {s} n)\n{{\n    uint64_t h = 0;\n"
            f"    for ({s} i = 0; i < n; i++)\n        h = h * 31 + (uint64_t)mid[off[i]];\n    return h;\n}}",
        ]:
            self.helper(text)
        self.hand = self.name("fz_hand")
        self.helper(
            f"uint64_t {self.hand}(uint32_t p)\n{{\n    uint64_t h = 0;\n"
            f"    {f['turn']}({a}, ({u})(p % {n + 1}));\n"
            f"    h = h * 31 + {f['spread']}({a}, ({s})((p / 3 % {n // 2}) * 2 + 2));\n"
            f"    h = h * 31 + {f['wrapped']}({a}, p % {n}, p / 7 % {n});\n"
            f"    {f['fill']}(&{box}, {n}, 1 + p % {n - 1});\n"
            f"    h = h * 31 + {f['use']}({a}, &{box}, {n});\n"
            f"    h = h * 31 + {f['between']}({a}, {n}, p / 5 % {n});\n"
            f"    {f['order']}({order}, {offsets}, {n});\n"
            f"    h = h * 31 + {f['gather']}({a}, {order}, ({u})(p / 11 % {n + 1}));\n"
            f"    {f['scatter']}({a}, {order}, ({u})(p / 13 % {n + 1}));\n"
            f"    {f['shifts']}({a}, {offsets}, {n});\n"
            f"    h = h * 31 + {f['pick']}({a} + {n // 2}, {offsets}, ({s})(p / 17 % {n + 1}));\n"
            f"    for (int i = 0; i < {n}; i++)\n        h = h * 31 + (uint64_t){a}[i];\n    return h;\n}}")

    # ---- pointers that may be null, and pointers to pointers

    def pointers_data(self):
        r = self.r
        t = r.choice(WHOLE)
        for n in range(4):
            self.out.append(f"{t} g_v{n} = {self.constant(t)};")
        self.out.append(f"{t} *g_p[4] = {{&g_v0, &g_v1, {r.choice(['0', '&g_v2'])}, &g_v3}};")
        self.out.append(f"{t} *g_cur = &g_v1;")
        self.out.append(f"{t} **g_at = &g_p[0];")
        total = self.name("fz_total")
        self.helper(f"uint64_t {total}(void)\n{{\n    uint64_t h = (uint64_t)g_v0 + (uint64_t)g_v1 * 3 + (uint64_t)g_v2 * 5"
                    f" + (uint64_t)g_v3 * 7;\n    for (int i = 0; i < 4; i++)\n"
                    f"        h = h * 31 + (g_p[i] ? (uint64_t)*g_p[i] : 99);\n    return h * 31 + (g_cur ? *g_cur : 1);\n}}")
        ways = {
            "read": f"{t} F(const {t} *p)\n{{\n    return p ? *p : ({t}){r.randint(0, 99)};\n}}",
            "write": f"int F({t} *p, {t} v)\n{{\n    if (!p)\n        return 0;\n    *p = v;\n    return 1;\n}}",
            "both": f"{t} F(const {t} *a, const {t} *b)\n{{\n    if (a && b)\n        return ({t})((uint64_t)*a + (uint64_t)*b);\n"
                    f"    return a ? *a : b ? *b : 0;\n}}",
            "exchange": f"void F({t} *a, {t} *b)\n{{\n    {t} x = *a;\n    *a = *b;\n    *b = x;\n}}",
            "point": f"void F({t} **where, {t} *what)\n{{\n    *where = what;\n}}",
            "follow": f"{t} F({t} **pp)\n{{\n    return pp && *pp ? **pp : 7;\n}}",
            "swap": f"void F({t} **a, {t} **b)\n{{\n    {t} *x = *a;\n    *a = *b;\n    *b = x;\n}}",
            "choose": f"{t} *F({t} *a, {t} *b, int c)\n{{\n    return c ? a : b;\n}}",
            "first": f"{t} *F({t} **list, int n)\n{{\n    for (int i = 0; i < n; i++)\n        if (list[i])\n"
                     f"            return list[i];\n    return 0;\n}}",
            "out": f"int F(uint32_t i, {t} **found)\n{{\n    if (i % 5 == 4)\n        return -1;\n"
                   f"    *found = g_p[i % 4];\n    return *found != 0;\n}}",
            "bump": f"void F({t} **pp)\n{{\n    if (*pp)\n        **pp = ({t})((uint64_t)**pp + 1);\n}}",
        }
        names = {}
        for kind, text in ways.items():
            names[kind] = "fzx_" + self.name(kind)
            self.helper(text.replace("F(", names[kind] + "(", 1))
        where = lambda: self.r.choice([f"&g_v{self.r.randrange(4)}", f"g_p[{self.index(4)}]", "g_cur", "0"])
        sure = lambda: f"&g_v{self.r.randrange(4)}"
        wrap = self.name("fz_out")
        self.helper(f"uint64_t {wrap}(uint32_t i)\n{{\n    {t} *found = 0;\n    {t} own = 5;\n    {t} *other = &own;\n"
                    f"    int how = {names['out']}(i, &found);\n    if (i & 1)\n        {names['swap']}(&found, &other);\n"
                    f"    return (uint64_t)how * 1000 + (found ? (uint64_t)*found : 88) + (other ? (uint64_t)*other : 77);\n}}")
        self.calls = [
            lambda: f"{names['read']}({where()})",
            lambda: f"{names['write']}({where()}, ({t})sum)",
            lambda: f"{names['both']}({where()}, {where()})",
            lambda: f"({names['exchange']}({sure()}, {sure()}), {total}())",
            lambda: f"({names['point']}(&g_p[{self.index(4)}], {where()}), {total}())",
            lambda: f"({names['point']}(g_at, {sure()}), {total}())",
            lambda: f"({names['point']}(&g_cur, {where()}), {total}())",
            lambda: f"{names['follow']}(&g_p[{self.index(4)}])",
            lambda: f"{names['follow']}({self.r.choice(['g_at', '&g_cur', '0'])})",
            lambda: f"({names['swap']}(&g_p[{self.index(4)}], {self.r.choice(['&g_cur', f'&g_p[{self.index(4)}]'])}), {total}())",
            lambda: f"*{names['choose']}({sure()}, {sure()}, p & 1)",
            lambda: f"{names['read']}({names['first']}(g_p + {self.r.randrange(3)}, {self.r.randrange(2)}))",
            lambda: f"{wrap}({self.index(10)})",
            lambda: f"({names['bump']}(&g_p[{self.index(4)}]), {total}())",
            lambda: f"((g_at = &g_p[{self.index(4)}]), {names['follow']}(g_at))",
        ]
        self.both_ends()
        self.handed()

    def pointers(self):
        return [f"sum = sum * 31 + {self.hand}(p);", *self.some()]

    # ---- constant tables and static data, several small ones side by side

    def data_data(self):
        r = self.r
        tables = []
        common = r.choice(WHOLE)
        for n in range(r.randint(4, 8)):
            t, length = common if r.random() < 0.5 else r.choice(WHOLE), r.choice([2, 3, 4, 4, 8, 10])
            const = r.choice(["const ", "const ", ""])
            self.out.append(f"{const}{t} g_d{n}[{length}] = {{{', '.join(self.constant(t) for _ in range(length))}}};")
            tables.append((f"g_d{n}", t, length, "const" not in const))
        for x, t, length, writable in tables:
            f = self.name("fz_look")
            how = r.choice(["plain", "plain", "offset", "sum", "below", "mask", "find", "local"])
            if how == "plain":
                body = f"return {x}[i % {length}];"
            elif how == "offset":
                k = r.randint(1, 20)
                body = f"uint32_t v = i % {length} + {k};\n    return {x}[v - {k}];"
            elif how == "sum":
                body = (f"{t} s = 0;\n    for (uint32_t k = 0; k <= i % {length}; k++)\n        s = ({t})((uint64_t)s + (uint64_t){x}[k]);\n"
                        f"    return s;")
            elif how == "below":
                k = r.randint(1, 9)
                body = f"int v = (int)(i % {length}) + {k};\n    return v >= {k} ? {x}[v - {k}] : 0;"
            elif how == "mask":
                body = f"return {x}[i & {length // 2 * 2 - 1 if length & (length - 1) else length - 1}];" \
                    if length in (2, 4, 8) else f"return {x}[i % {length}] ^ {x}[(i + 1) % {length}];"
            elif how == "find":
                body = (f"for (int k = 0; k < {length}; k++)\n        if ({x}[k] == ({t})i)\n            return k;\n"
                        f"    return 99;")
                t = "int"
            else:
                own = ", ".join(self.constant(t) for _ in range(4))
                body = f"static const {t} own[4] = {{{own}}};\n    return ({t})((uint64_t)own[i % 4] + (uint64_t){x}[i % {length}]);"
            self.helper(f"{t} {f}(uint32_t i)\n{{\n    {body}\n}}")
            self.calls.append(lambda f=f, length=length: f"{f}({self.index(length + 2)})")
            if writable:
                w = self.name("fz_set")
                self.helper(f"void {w}(uint32_t i)\n{{\n    {x}[i % {length}] = ({t})((uint64_t){x}[i % {length}] + 1);\n}}")
                self.calls.append(lambda w=w, f=f, length=length: f"({w}({self.index(length)}), {f}({self.index(length)}))")

    def data(self):
        return self.some()

    # ---- signed arithmetic that must not overflow, and bit idioms

    def arithmetic_data(self):
        r = self.r
        ways = []
        for _ in range(r.randint(7, 11)):
            f = self.name("fz_a")
            kind = r.choice(["greater", "times", "shifts", "divide", "absolute", "rotate", "swap", "pack", "unpack",
                             "bits", "extend", "average", "sign", "wide", "range", "align"])
            t = r.choice(["int32_t", "int64_t", "int16_t", "int8_t"])
            u = r.choice(["uint32_t", "uint64_t"])
            width = 32 if u == "uint32_t" else 64
            small = "(int)(a % 2001) - 1000"
            k = r.randint(1, width - 1)
            if kind == "greater":
                body = f"int i = {small};\n    return (i + 1 > i) + (i - {r.randint(1, 9)} < i) * 2 + (i * 2 > i) * 4;"
            elif kind == "times":
                n = r.choice([2, 3, 4, 7, 8, 16])
                body = f"int i = {small};\n    return (uint64_t)(i * {n} / {n}) + (uint64_t)(i / {n} * {n}) * 3 + (uint64_t)(i * {n} / {r.choice([2, 5])});"
            elif kind == "shifts":
                n = r.randint(1, 20)
                body = f"int i = {small};\n    return (uint64_t)((i * {1 << n}) >> {n}) + (uint64_t)(i >> {r.randint(1, 30)});"
            elif kind == "divide":
                n = r.choice([2, 4, 3, 5, 7, 8, 10, 16, 100, -2, -3, -7])
                body = f"{t} i = ({t})a;\n    return (uint64_t)(i / {n}) * 1000 + (uint64_t)(i % {n});"
            elif kind == "absolute":
                body = f"int i = {small}, j = (int)(b % 2001) - 1000;\n    int d = i - j;\n    return d < 0 ? -d : d;"
            elif kind == "rotate":
                how = r.choice([f"x << {k} | x >> {width - k}", f"x >> {k} | x << {width - k}",
                                f"x << (b & {width - 1}) | x >> (-b & {width - 1})",
                                f"x >> (b & {width - 1}) | x << (-b & {width - 1})"])
                body = f"{u} x = ({u})a;\n    return ({u})({how});"
            elif kind == "swap":
                body = f"{u} x = ({u})a, y = 0;\n    for (int i = 0; i < {width // 8}; i++)\n        y = y << 8 | (x >> (i * 8) & 0xff);\n    return y;" \
                    if r.random() < 0.3 else \
                    ("uint32_t x = (uint32_t)a;\n    return x >> 24 | (x >> 8 & 0xff00) | (x << 8 & 0xff0000) | x << 24;"
                     if r.random() < 0.6 else "return __builtin_bswap64(a) + __builtin_bswap32((uint32_t)b) + __builtin_bswap16((uint16_t)b);")
            elif kind == "pack":
                body = "unsigned char c[4] = {a, a >> 8, b, b >> 8};\n    return c[0] | c[1] << 8 | c[2] << 16 | (uint32_t)c[3] << 24;" \
                    if r.random() < 0.5 else \
                    f"return (uint64_t)(uint16_t)a | (uint64_t)(uint16_t)b << {r.choice([16, 32, 48])} | (uint64_t)(uint8_t)(a >> 16) << {r.choice([24, 40, 56])};"
            elif kind == "unpack":
                body = (f"uint16_t hi = a >> {r.choice([16, 32, 48])};\n    int8_t lo = a >> {r.choice([0, 8, 24])};\n"
                        f"    int16_t mid = a >> {r.choice([8, 16, 40])};\n    return (uint64_t)hi * 3 + (uint64_t)lo * 5 + (uint64_t)mid;")
            elif kind == "bits":
                body = r.choice([
                    "int n = 0;\n    for (uint64_t x = a; x; x &= x - 1)\n        n++;\n    return n;",
                    "int n = 0;\n    for (uint32_t x = (uint32_t)a; x > 1; x >>= 1)\n        n++;\n    return n;",
                    "return (a & -a) + ((a | (a - 1)) ^ b);",
                    f"uint64_t x = a;\n    x |= 1ULL << (b % 64);\n    x &= ~(1ULL << {r.randrange(64)});\n    x ^= 1ULL << {r.randrange(64)};\n    return x + (x >> {r.randrange(64)} & 1);",
                    "return __builtin_popcountll(a) + __builtin_ctzll(a | 1ULL << 63) + __builtin_clz((uint32_t)b | 1);"])
            elif kind == "extend":
                n = r.randint(1, 30)
                body = f"int32_t x = (int32_t)((uint32_t)a << {n}) >> {n};\n    return (uint64_t)x + (uint64_t)(int64_t)({t})b;"
            elif kind == "average":
                body = f"{u} x = ({u})a, y = ({u})b;\n    return (x & y) + ((x ^ y) >> 1);"
            elif kind == "sign":
                body = f"{t} i = ({t})a, j = ({t})b;\n    return (i > j) - (i < j) + (i < 0 ? 10 : 20) + (i >= j ? 100 : 200);"
            elif kind == "wide":
                body = r.choice([
                    "return (uint64_t)((unsigned __int128)a * b >> 64);",
                    "return (uint64_t)(uint32_t)a * (uint32_t)b;",
                    "return (uint64_t)((int64_t)(int32_t)a * (int32_t)b);",
                    "uint64_t s;\n    int c = __builtin_add_overflow(a, b, &s);\n    return s * 2 + c;",
                    "int32_t s;\n    int c = __builtin_mul_overflow((int32_t)a, (int32_t)b, &s);\n    return (uint64_t)s * 2 + c;"])
            elif kind == "range":
                low = r.randint(1, 200)
                high = low + r.randint(1, 60)
                body = f"int c = (int)(a % 300);\n    return (c >= {low} && c <= {high}) + (c < {low} || c > {high}) * 2 + (c == 3 || c == 5 || c == 9 || c == 11) * 4;"
            else:
                n = r.choice([4, 8, 16, 64, 4096])
                body = f"uint64_t x = a % 100000;\n    return ((x + {n - 1}) & ~(uint64_t){n - 1}) + x % {n} * 7 + x / {n};"
            self.helper(f"uint64_t {f}(uint64_t a, uint64_t b)\n{{\n    {body}\n}}")
            ways.append(f)
        self.calls = [lambda f=f: f"{f}({self.r.choice(['p', 'sum', 'sum * 0x9e3779b97f4a7c15ULL'])}, "
                                  f"{self.r.choice(['p', 'sum >> 7', str(self.r.getrandbits(40))])})" for f in ways]

    def arithmetic(self):
        return self.some()

    # ---- arrays of several dimensions, large frames, recursion, goto

    def frames_data(self):
        r = self.r
        t = r.choice(WHOLE)
        n, m = r.choice([(3, 4), (4, 4), (8, 8), (5, 7), (2, 16)])
        self.out.append(f"{t} g_m[{n}][{m}];")
        self.out.append(f"{t} g_q[3][{m}][2];")
        total = self.name("fz_total")
        self.helper(f"uint64_t {total}(void)\n{{\n    uint64_t h = 0;\n    for (int i = 0; i < {n}; i++)\n"
                    f"        for (int j = 0; j < {m}; j++)\n            h = h * 31 + (uint64_t)g_m[i][j];\n"
                    f"    for (int i = 0; i < 3; i++)\n        for (int j = 0; j < {m}; j++)\n"
                    f"            h = h * 31 + (uint64_t)g_q[i][j][0] + (uint64_t)g_q[i][j][1] * 3;\n    return h;\n}}")
        large = r.choice([40, 100, 520, 600])
        deep = self.name("fz_rec")
        twice = self.name("fz_rec")
        even, odd = self.name("fz_rec"), self.name("fz_rec")
        self.head.append(f"uint64_t {odd}(uint32_t n, uint64_t a);")
        self.helper(f"uint64_t {deep}(uint32_t n)\n{{\n    {t} own[{r.choice([2, 5, 9])}];\n"
                    f"    for (int i = 0; i < (int)(sizeof own / sizeof own[0]); i++)\n        own[i] = ({t})(n * {r.randint(3, 99)} + i);\n"
                    f"    uint64_t below = n % 7 ? {deep}(n % 7 - 1) : {r.randint(1, 9)};\n"
                    f"    return below * 31 + (uint64_t)own[n % (sizeof own / sizeof own[0])] + (uint64_t)own[0];\n}}")
        self.helper(f"uint64_t {twice}(uint32_t n)\n{{\n    n %= 10;\n    if (n < 2)\n        return n + {r.randint(1, 5)};\n"
                    f"    return {twice}(n - 1) * 3 + {twice}(n - 2);\n}}")
        self.helper(f"uint64_t {even}(uint32_t n, uint64_t a)\n{{\n    n %= 40;\n    return n ? {odd}(n - 1, a * 3 + 1) : a;\n}}")
        self.helper(f"uint64_t {odd}(uint32_t n, uint64_t a)\n{{\n    n %= 40;\n    return n ? {even}(n - 1, a ^ {r.randint(1, 999)}) : a + 1;\n}}")
        f = {x: self.name("fz_f") for x in ("set", "row", "column", "cube", "local", "large", "jump", "out", "pointer")}
        self.helper(f"void {f['set']}(uint32_t i, uint32_t j, {t} v)\n{{\n    g_m[i % {n}][j % {m}] = v;\n"
                    f"    g_q[i % 3][j % {m}][v & 1] = ({t})(v + 1u);\n}}")
        self.helper(f"uint64_t {f['row']}(uint32_t i)\n{{\n    uint64_t s = 0;\n    for (int j = 0; j < {m}; j++)\n"
                    f"        s = s * 7 + (uint64_t)g_m[i % {n}][j];\n    return s;\n}}")
        self.helper(f"uint64_t {f['column']}(uint32_t j)\n{{\n    uint64_t s = 0;\n    for (int i = 0; i < {n}; i++)\n"
                    f"        s = s * 7 + (uint64_t)g_m[i][j % {m}];\n    return s;\n}}")
        self.helper(f"uint64_t {f['cube']}(uint32_t k)\n{{\n    for (int i = 0; i < 3; i++)\n"
                    f"        for (int j = 0; j < {m}; j++)\n            for (int h = 0; h < 2; h++)\n"
                    f"                g_q[i][j][h] = ({t})((uint64_t)g_q[i][j][h] + i * 100 + j * 10 + h + k);\n    return g_q[k % 3][k % {m}][k % 2];\n}}")
        self.helper(f"uint64_t {f['local']}(uint32_t p)\n{{\n    {t} own[4][5];\n    for (int i = 0; i < 4; i++)\n"
                    f"        for (int j = 0; j < 5; j++)\n            own[i][j] = ({t})(p * (i + 1) + j);\n"
                    f"    own[p % 4][p % 5] = ({t})((uint64_t)own[p % 4][p % 5] + 3);\n    return (uint64_t)own[(p + 1) % 4][p % 5] + (uint64_t)own[p % 4][(p + 2) % 5] * 9;\n}}")
        self.helper(f"uint64_t {f['large']}(uint32_t p)\n{{\n    uint64_t big[{large}];\n    for (uint32_t i = 0; i < {large}; i++)\n"
                    f"        big[i] = i * (uint64_t)p + {r.randint(1, 99)};\n    big[p % {large}] ^= 0xffff;\n    uint64_t s = 0;\n"
                    f"    for (uint32_t i = 0; i < {large}; i += {r.choice([1, 3, 7])})\n        s = s * 5 + big[i];\n"
                    f"    return s + big[p * 37 % {large}] + big[{large - 1}];\n}}")
        a, b = r.randint(3, 20), r.randint(3, 20)
        self.helper(f"uint64_t {f['jump']}(uint32_t p)\n{{\n    uint64_t s = 0;\n    uint32_t i = 0, k = p % 50;\n"
                    f"    if (k > {a * 2})\n        goto middle;\nagain:\n    s = s * 3 + i;\nmiddle:\n    i++;\n"
                    f"    if (i < {a})\n        goto again;\n    if (k) {{\n        k--;\n        s ^= k;\n        if (k % {b})\n"
                    f"            goto middle;\n        goto again;\n    }}\n    return s + i;\n}}")
        self.helper(f"int {f['out']}(uint32_t p)\n{{\n    int found = -1;\n    for (int i = 0; i < {n}; i++)\n"
                    f"        for (int j = 0; j < {m}; j++)\n            if (g_m[i][j] == ({t})p) {{\n"
                    f"                found = i * 100 + j;\n                goto done;\n            }}\ndone:\n    return found;\n}}")
        self.helper(f"uint64_t fzx_{f['pointer']}({t} (*rows)[{m}], uint32_t i)\n{{\n    {t} *row = rows[i % {n}];\n"
                    f"    row[i % {m}] = ({t})((uint64_t)row[i % {m}] + 1);\n    return (uint64_t)row[(i + 1) % {m}] + (uint64_t)rows[0][i % {m}];\n}}")
        self.calls = [
            lambda: f"({f['set']}(p, {self.index(m)}, ({t})sum), {total}())",
            lambda: f"{f['row']}({self.index(n)})", lambda: f"{f['column']}({self.index(m)})",
            lambda: f"{f['cube']}(p)", lambda: f"{f['local']}((uint32_t)sum % 97)",
            lambda: f"{f['large']}(p)", lambda: f"{f['jump']}((uint32_t)sum % 101 + p)",
            lambda: f"{f['out']}(g_m[{self.index(n)}][{self.index(m)}])",
            lambda: f"fzx_{f['pointer']}(g_m, p)",
            lambda: f"{deep}(p % 13)", lambda: f"{twice}(p)", lambda: f"{even}(p, sum)",
        ]

    def frames(self):
        return self.some()


def source(seed):
    """The program's text, before preprocessing."""
    return Common(seed).program()
