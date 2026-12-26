"""Short loops over one of several global arrays that lie beside each other: by index and by pointer, up and down, one
to three rounds, with the end in the instruction, in a variable or set in another block. Stranger ones have two indexes,
steps of two or three, a table of structures, a pointer kept in a global or in a structure, a second way into the
middle, or an inner loop that begins where the outer one stands. Built without optimization
such a loop keeps its bases and ends as numbers of their own, and each can be the number of the neighbour. Beside the
pointer or counter lie locals of other widths, and the address of one of them may be given to a call.

Every program has a defined meaning: no index or pointer leaves [start of the array, its end]."""
import random

TYPES = ["int8_t", "uint8_t", "int16_t", "uint16_t", "int32_t", "uint32_t", "int64_t", "uint64_t"]
COUNTERS = ["int", "unsigned", "long", "unsigned long", "int", "short", "unsigned char"]


class Walks:
    def __init__(self, seed):
        self.r = random.Random(f"walks {seed}")
        self.arrays, self.scalars, self.out = [], [], ["#include <stdint.h>"]
        self.helpers = {}       # name: text of a function that is given the address of a local

    def data(self):
        r = self.r
        common = r.choice(TYPES)        # neighbours of one type are taken for one most easily
        for n in range(r.randint(3, 7)):
            t = common if r.random() < 0.6 else r.choice(TYPES)
            length = r.choice([1, 2, 2, 2, 3, 3, 4, 4, 6, 8, 9])
            name, kind = f"g_a{n}", r.choices(["set", "zero", "const"], weights=[6, 2, 1])[0]
            values = ", ".join(str(r.randint(1, 120)) for _ in range(length))
            start = "const " if kind == "const" else ""
            self.out.append(f"{start}{t} {name}[{length}]" + ("" if kind == "zero" else f" = {{{values}}}") + ";")
            self.arrays.append((name, t, length, kind == "const"))
            if r.random() < 0.25:
                self.out.append(f"int64_t g_s{n} = {r.randint(1, 99)};")
                self.scalars.append(f"g_s{n}")

    def element(self, t, x, name, base):
        """What the loop does with the element x of the array."""
        r = self.r
        writable = [a for a in self.arrays if not a[3]]
        constant = next(c for a, _, _, c in self.arrays if a == name)
        choices = ["sum", "sum", "hash"]
        if not constant:
            choices += ["first", "first", "change"]
        if writable:
            choices.append("other")
        kind = r.choice(choices)
        if kind == "sum":
            return f"sum += (uint64_t){x};"
        if kind == "hash":
            return f"sum = sum * 31 + (uint64_t){x};"
        if kind == "first":         # a write into the array that is walked, at a fixed place
            return f"{name}[{base}] = {x}; sum += (uint64_t){x};"
        if kind == "change":
            return f"{x} = ({t})({x} + 1); sum += (uint64_t){x};"
        other, kind_, length, _ = r.choice(writable)
        return f"{other}[{r.randrange(length)}] = ({kind_}){x}; sum += (uint64_t){x};"

    def function(self, n):
        r = self.r
        name, t, length, constant = r.choice(self.arrays)
        rounds = min(r.randint(1, 3), length)
        low = r.choice([0, 0, length - rounds])
        high = low + rounds
        way = r.choice(["index up", "index down", "pointer up", "pointer down"])
        end = r.choice(["instruction", "instruction", "variable", "variable", "global", "block", "argument"])
        lines = ["uint64_t sum = 0;"]
        # The number where the walk stops, on the side it walks to.
        down = way.endswith("down")
        limit = str(low if down else high)
        if end == "variable":
            lines.append(f"long limit = {limit};")
            limit = "limit"
        elif end == "global":
            self.out.append(f"long g_n{n} = {limit};")
            limit = f"g_n{n}"
        elif end == "block":
            nearer = high - 1 if down else low + 1
            lines.append(f"long limit;\n    if (p & 1) {{\n        limit = {limit};\n    }} else {{\n"
                         f"        limit = {nearer};\n    }}")
            limit = "limit"
        elif end == "argument":
            lines.append(f"long limit = {f'{high - 1} - (long)(p % {rounds})' if down else f'{low + 1} + p % {rounds}'};")
            limit = "limit"
        form = r.choice(["for", "do", "while"])
        if way.startswith("index"):
            counter = r.choice(COUNTERS)
            body = self.element(t, f"{name}[i]", name, low)
            if not down:
                test = f"i {r.choice(['<', '<', '!='])} {limit}"
                if form == "for":
                    lines.append(f"for ({counter} i = {low}; {test}; i++) {{ {body} }}")
                elif form == "do":
                    lines.append(f"{counter} i = {low};\n    do {{ {body} }} while (++{test});")
                else:
                    lines.append(f"{counter} i = {low};\n    while ({test}) {{ {body} i++; }}")
            else:
                start = high
                if form == "for" and low > 0 and end == "instruction":
                    lines.append(f"for ({counter} i = {high - 1}; i >= {limit}; i--) {{ {body} }}")
                elif form == "do":
                    lines.append(f"{counter} i = {start};\n    do {{ --i; {body} }} while (i != {limit});")
                else:
                    lines.append(f"for ({counter} i = {start}; i != {limit};) {{ i--; {body} }}")
        else:
            body = self.element(t, "*q", name, low)
            qualified = f"const {t}" if constant else t
            stop = f"{name} + {limit}"
            if end in ("variable", "block") and r.random() < 0.6:
                lines.append(f"{qualified} *stop = {stop};")
                stop = "stop"
            first = f"{name} + {high if down else low}"
            if not down:
                test = f"q {r.choice(['<', '!='])} {stop}"
                if form == "for":
                    lines.append(f"for ({qualified} *q = {first}; {test}; q++) {{ {body} }}")
                elif form == "do":
                    lines.append(f"{qualified} *q = {first};\n    do {{ {body} }} while (++{test});")
                else:
                    lines.append(f"{qualified} *q = {first};\n    while ({test}) {{ {body} q++; }}")
            else:
                test = f"q {r.choice(['>', '!='])} {stop}"
                if form == "do":
                    lines.append(f"{qualified} *q = {first};\n    do {{ --q; {body} }} while ({test});")
                else:
                    lines.append(f"{qualified} *q = {first};\n    while ({test}) {{ --q; {body} }}")
        if r.random() < 0.7:
            self.beside(lines)
        lines.append("return sum;")
        return f"uint64_t func_{n}(uint32_t p)\n{{\n" + "".join(f"    {x}\n" for x in lines) + "}"

    # ---- stranger loops. Each gives its lines: declarations, and last the loop as one piece.

    def pick(self, length=1, writable=False):
        found = [a for a in self.arrays if a[2] >= length and not (writable and a[3])]
        return self.r.choice(found) if found else None

    def two_indexes(self, n):
        r = self.r
        name, t, length, constant = self.pick()
        counter = r.choice(["int", "long", "short"])
        swap = not constant and r.random() < 0.6
        kind = r.choice(["inward", "inward pointers", "across"])
        other = self.pick(writable=True)
        if kind == "across" and other:
            to, u, size, _ = other
            many = min(length, size)
            return [f"for ({counter} i = 0, k = {many}; i < {many}; i++) {{ --k; {to}[k] = ({u}){name}[i]; "
                    f"sum = sum * 31 + (uint64_t){to}[k]; }}"]
        if kind == "inward pointers":
            q = f"const {t}" if constant else t
            both = (f"{t} x = *a; *a = *b; *b = x; sum = sum * 31 + (uint64_t)x;" if swap
                    else "sum = sum * 31 + (uint64_t)*a + 3 * (uint64_t)*b;")
            return [f"{q} *a = {name};", f"{q} *b = {name} + {length};",
                    f"while (a < b) {{ --b; {both} if (a != b) {{ a++; }} }}"]
        both = (f"{t} x = {name}[i]; {name}[i] = {name}[j]; {name}[j] = x; sum = sum * 31 + (uint64_t)x;" if swap
                else f"sum = sum * 31 + (uint64_t){name}[i] + 3 * (uint64_t){name}[j];")
        return [f"{counter} i = 0;", f"{counter} j = {length - 1};", f"while (i < j) {{ {both} i++; j--; }}"]

    def steps(self, n):
        r = self.r
        step = r.choice([2, 2, 3])
        found = self.pick(step)
        if not found:
            return self.two_indexes(n)
        name, t, length, constant = found
        rounds = r.randint(1, length // step)
        low = r.choice([0, 0, length - rounds * step, r.randint(0, length - rounds * step)])
        end = low + rounds * step
        pointer, down = r.random() < 0.5, r.random() < 0.5
        x, q = ("*q", f"const {t}" if constant else t) if pointer else (f"{name}[i]", r.choice(["int", "long", "unsigned long"]))
        body = self.element(t, x, name, low)
        if r.random() < 0.4:        # its neighbour within the step
            body += f" sum += (uint64_t){'q[1]' if pointer else f'{name}[i + 1]'};"
        var, first, last = ("q", f"{name} + {low}", f"{name} + {end}") if pointer else ("i", low, end)
        if down:
            test = f"{var} {r.choice(['>', '!='])} {first}"
            return [f"{q} {'*' if pointer else ''}{var} = {last};", f"while ({test}) {{ {var} -= {step}; {body} }}"]
        test = f"{var} {r.choice(['<', '!='])} {last}"
        return [f"for ({q} {'*' if pointer else ''}{var} = {first}; {test}; {var} += {step}) {{ {body} }}"]

    def table(self, n):
        r = self.r
        types = [r.choice(TYPES) for _ in range(3)]
        length = r.choice([1, 2, 3, 4])
        tag, name = f"S{n}", f"g_t{n}"
        self.out.append(f"struct {tag} {{ {types[0]} f0; {types[1]} f1; {types[2]} f2[2]; }};")
        rows = ", ".join("{%d, %d, {%d, %d}}" % tuple(r.randint(1, 120) for _ in range(4)) for _ in range(length))
        self.out.append(f"struct {tag} {name}[{length}]" + (f" = {{{rows}}}" if r.random() < 0.7 else "") + ";")
        low = r.choice([0, 0, length - 1])
        pointer, down = r.random() < 0.5, r.random() < 0.5
        at = "q->" if pointer else f"{name}[i]."
        field = r.choice(["f0", "f1", "f2"])
        u = types[int(field[1])]
        x = at + field + ("[j]" if field == "f2" else "")
        writable = [a for a in self.arrays if not a[3]]
        kind = r.choice(["sum", "change", "first", "other" if writable else "sum"])
        if kind == "sum":
            body = f"sum = sum * 31 + (uint64_t){x};"
        elif kind == "change":
            body = f"{x} = ({u})({x} + 1); sum += (uint64_t){x};"
        elif kind == "first":
            body = f"{name}[{low}].f0 = ({types[0]}){x}; sum += (uint64_t){x};"
        else:
            to, v, size, _ = r.choice(writable)
            body = f"{to}[{r.randrange(size)}] = ({v}){x}; sum += (uint64_t){x};"
        if field == "f2":
            body = f"for (int j = 0; j < 2; j++) {{ {body} }}"
        var = "q" if pointer else "i"
        head = f"struct {tag} *q" if pointer else f"{r.choice(['int', 'unsigned long'])} i"
        first, last = (f"{name} + {low}", f"{name} + {length}") if pointer else (low, length)
        if down:
            return [f"{head} = {last};", f"while ({var} != {first}) {{ --{var}; {body} }}"]
        return [f"for ({head} = {first}; {var} != {last}; {var}++) {{ {body} }}"]

    def kept_pointer(self, n):
        r = self.r
        name, t, length, constant = self.pick()
        q = f"const {t}" if constant else t
        low = r.choice([0, 0, length - 1])
        where = r.choice(["global", "global structure", "local structure", "set in data"])
        down = r.random() < 0.5
        first, last = f"{name} + {length if down else low}", f"{name} + {low if down else length}"
        lines, stop, after = [], last, ""
        # What stays in a global at the end must point into the array: one past it is the next variable, or is not.
        if where == "global":
            self.out.append(f"{q} *g_p{n};")
            at = f"g_p{n}"
            lines.append(f"{at} = {first};")
            after = f"\n    {at} = {name};"
        elif where == "set in data":
            self.out.append(f"{q} *g_p{n} = {name} + {length - 1 if down else low};")
            at = "q"
            lines.append(f"{q} *q = g_p{n}{' + 1' if down else ''};")
        else:
            self.out.append(f"struct C{n} {{ {q} *at; {q} *end; long n; }};")
            if where == "global structure":
                self.out.append(f"struct C{n} g_c{n};")
                c = f"g_c{n}"
                after = f"\n    {c}.at = {name};\n    {c}.end = {name};"
            else:
                c = "c"
                lines.append(f"struct C{n} c;")
            lines += [f"{c}.at = {first};", f"{c}.end = {last};"]
            at, stop = f"{c}.at", f"{c}.end"
        body = self.element(t, f"*{at}", name, low)
        test = f"{at} != {stop}"
        step = f"--{at}; {body}" if down else f"{body} {at}++;"
        return lines + [f"while ({test}) {{ {step} }}{after}"]

    def middle(self, n):
        r = self.r
        name, t, length, constant = self.pick()
        low = r.choice([0, 0, length - 1, r.randrange(length)])
        high = length
        down, pointer = r.random() < 0.5, r.random() < 0.5
        first, last = (high - 1, low) if down else (low, high - 1)
        var = "q" if pointer else "i"
        if pointer:
            head = f"{f'const {t}' if constant else t} *q = {name} + {first};"
            last, x = f"{name} + {last}", "*q"
        else:
            head, x = f"long i = {first};", f"{name}[i]"
        body = self.element(t, x, name, low)
        go = f"{var}--" if down else f"{var}++"
        if r.random() < 0.5:        # the only way in is past the step
            return [head, f"goto inside;\n    do {{ {go};\n    inside: {body} }} while ({var} != {last});"]
        return [head, f"if (p & 1) {{ goto inside; }}\n    for (;;) {{ sum = sum * 3;\n    inside: {body} "
                      f"if ({var} == {last}) {{ break; }} {go}; }}"]

    def nested(self, n):
        r = self.r
        name, t, length, constant = self.pick()
        low = r.choice([0, 0, length - 1, r.randrange(length)])
        down, pointer = r.random() < 0.5, r.random() < 0.5
        q = f"const {t}" if constant else t
        counter = r.choice(["int", "long", "unsigned long"])
        outer, inner = ("*q", "*s") if pointer else (f"{name}[i]", f"{name}[j]")
        if not constant and r.random() < 0.5:     # one pass of a sort
            body = (f"if ({inner} < {outer}) {{ {t} x = {inner}; {inner} = {outer}; {outer} = x; }} "
                    f"sum = sum * 31 + (uint64_t){inner};")
        else:
            body = self.element(t, inner, name, low)
        if pointer:
            if down:
                return [f"{q} *q = {name} + {length};",
                        f"while (q != {name} + {low}) {{ --q; for ({q} *s = q + 1; s != {name} + {low};) {{ --s; {body} }} }}"]
            return [f"for ({q} *q = {name} + {low}; q != {name} + {length}; q++) "
                    f"{{ for ({q} *s = q; s != {name} + {length}; s++) {{ {body} }} }}"]
        if down:
            return [f"{counter} i = {length};",
                    f"while (i != {low}) {{ i--; for ({counter} j = i + 1; j != {low};) {{ j--; {body} }} }}"]
        return [f"for ({counter} i = {low}; i < {length}; i++) {{ for ({counter} j = i; j < {length}; j++) {{ {body} }} }}"]

    def strange(self, n):
        r = self.r
        form = r.choice([self.two_indexes, self.steps, self.table, self.kept_pointer, self.middle, self.nested])
        lines = ["uint64_t sum = 0;", *form(n)]
        if r.random() < 0.6:
            self.beside(lines)
        lines.append("return sum;")
        return f"uint64_t func_{n}(uint32_t p)\n{{\n" + "".join(f"    {x}\n" for x in lines) + "}"

    def helper(self, kind, t):
        name = f"{kind}_{t}"
        what = f"g_seen += (uint64_t)*x;" if kind == "look" else f"*x = ({t})(*x + 1);"
        self.helpers[name] = f"void {name}({t} *x)\n{{\n    {what}\n}}"
        return name

    def beside(self, lines):
        """Locals of several widths among the declarations in front of the loop, some of their addresses given away,
        before the loop or in it. The last line is the loop."""
        r = self.r
        uses = []
        for k in range(r.randint(1, 4)):
            t = r.choice(TYPES)
            lines.insert(r.randrange(1, len(lines)), f"{t} v{k} = {r.randint(1, 120)};")
            uses.append(f"sum += (uint64_t)v{k};")
            if k == 0 or r.random() < 0.4:
                call = f"{self.helper(r.choice(['look', 'bump']), t)}(&v{k});"
                where = r.choice(["before", "before", "after", "inside"])
                if where == "before":
                    declared = next(i for i, x in enumerate(lines) if x.startswith(f"{t} v{k} "))
                    lines.insert(r.randrange(declared + 1, len(lines)), call)
                elif where == "after":
                    uses.insert(0, call)
                elif "{" in lines[-1]:
                    head, brace, rest = lines[-1].partition("{ ")
                    if brace:
                        lines[-1] = f"{head}{brace}{call} {rest}"
        lines += uses

    def program(self):
        self.data()
        count = self.r.randint(5, 9)
        functions = [(self.strange if self.r.random() < 0.7 else self.function)(n) for n in range(2, count + 2)]
        results = [f"uint64_t g_r{n};" for n in range(2, count + 2)]
        calls = "".join(f"    g_r{n} = func_{n}({self.r.randint(0, 9)});\n" for n in range(2, count + 2))
        return "\n".join(self.out + results + ["uint64_t g_seen;", *self.helpers.values(), *functions,
                                               f"void func_1(void)\n{{\n{calls}}}"]) + "\n"


def source(seed):
    """The program's text, before preprocessing."""
    return Walks(seed).program()
