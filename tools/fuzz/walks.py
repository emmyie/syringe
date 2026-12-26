"""Short loops over one of several global arrays that lie beside each other: by index and by pointer, up and down, one
to three rounds, with the end in the instruction, in a variable or set in another block. Built without optimization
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
            length = r.choice([1, 2, 2, 2, 3, 3, 4, 4, 8])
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
        functions = [self.function(n) for n in range(2, count + 2)]
        results = [f"uint64_t g_r{n};" for n in range(2, count + 2)]
        calls = "".join(f"    g_r{n} = func_{n}({self.r.randint(0, 9)});\n" for n in range(2, count + 2))
        return "\n".join(self.out + results + ["uint64_t g_seen;", *self.helpers.values(), *functions,
                                               f"void func_1(void)\n{{\n{calls}}}"]) + "\n"


def source(seed):
    """The program's text, before preprocessing."""
    return Walks(seed).program()
