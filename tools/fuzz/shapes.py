"""A second kind of program, for what Csmith does not write: switches, loops that count down or search, small arrays
that lie beside each other, many parameters, division by constants, narrow and signed values.

Every program has a defined meaning by construction: arithmetic is done unsigned and then converted, every index is
masked to its array (each has a length that is a power of two, and every pointer parameter gets BUFFER elements),
divisors cannot be 0 or -1, shift counts are masked, loops are bounded, and functions only call later ones."""
import random

BUFFER = 16
TYPES = [f"{u}int{w}_t" for u in ("", "u") for w in (8, 16, 32, 64)]


def width(t):
    return int(t.split("int")[1].split("_")[0])


class Shapes:
    def __init__(self, seed):
        self.r = random.Random(f"shapes {seed}")
        self.scalars, self.arrays, self.tables, self.functions = [], [], [], []

    def type(self):
        return self.r.choices(TYPES, weights=[3, 2, 4, 2, 3, 2, 4, 3])[0]

    def constant(self, t):
        w = width(t)
        v = self.r.choice([0, 1, 2, 3, 7, 10, 100, -1, -2, -100, 127, 128, 255, 256, 1000, 65535, 1 << (w - 1),
                           (1 << (w - 1)) - 1, self.r.getrandbits(w), self.r.randint(-20, 20)])
        return f"(({t}){v % (1 << 64)}UL)"

    def program(self):
        out = []
        for n in range(self.r.randint(4, 10)):
            t = self.type()
            self.scalars.append((f"g_s{n}", t))
            out.append(f"{t} g_s{n} = {self.constant(t)};")
        for n in range(self.r.randint(3, 8)):
            t, size = self.type(), self.r.choice([2, 4, 4, 8, 8, 16])
            values = ", ".join(self.constant(t) for _ in range(size))
            constant = self.r.random() < 0.25
            (self.tables if constant else self.arrays).append((f"g_a{n}", t, size))
            out.append(f"{'const ' if constant else ''}{t} g_a{n}[{size}] = {{{values}}};")
        # Make the functions from the last one up, so that each can call those after it.
        count = self.r.randint(3, 9)
        bodies = [self.function(n) for n in range(count, 1, -1)]
        out += [head + ";" for head, _ in bodies]
        out += [head + "\n{\n" + body + "}" for head, body in reversed(bodies)]
        calls = [self.call(f) + ";" for f in self.functions]
        out.append("void func_1(void)\n{\n" + "".join(f"    {c}\n" for c in calls) + "}")
        return "#include <stdint.h>\n" + "\n".join(out) + "\n"

    def pointee(self, t):
        fitting = [name for name, kind, size in self.arrays if kind == t and size == BUFFER]
        return self.r.choice(fitting) if fitting else None

    def call(self, function, scope=None):
        name, _, parameters = function
        passed = []
        for _, t, pointer in parameters:
            if not pointer:
                passed.append(self.expression(t, 1, scope) if scope else self.constant(t))
                continue
            found = self.pointee(t)
            if scope:
                found = self.r.choice([found] * 2 + [p for p, kind in scope["pointers"] if kind == t] or [found])
            if found is None:
                found = f"g_b{t}"
            passed.append(found)
        return f"{name}({', '.join(passed)})"

    def function(self, n):
        parameters = []
        for k in range(self.r.choice([0, 1, 1, 2, 2, 3, 4, 5, 7, 8, 10])):
            parameters.append((f"p_{k}", self.type(), self.r.random() < 0.15))
        # A pointer parameter that a caller in the program can serve needs an array of BUFFER elements of its type.
        parameters = [(name, t, pointer and self.pointee(t) is not None) for name, t, pointer in parameters]
        result = self.r.choice(TYPES + ["void"])
        head = f"{result} func_{n}({', '.join(f"{t} {'*' if p else ''}{a}" for a, t, p in parameters) or 'void'})"
        scope = {"values": [(a, t) for a, t, p in parameters if not p], "pointers": [(a, t) for a, t, p in parameters if p],
                 "written": [], "loops": 0, "result": result, "calls": 0}
        lines = []
        for k in range(self.r.randint(1, 4)):
            t = self.type()
            lines.append(f"{t} l_{k} = {self.expression(t, 1, scope)};")
            scope["values"].append((f"l_{k}", t))
            scope["written"].append((f"l_{k}", t))
        for _ in range(self.r.randint(1, 5)):
            lines += self.statement(scope, 2)
        if result != "void":
            lines.append(f"return {self.expression(result, 2, scope)};")
        self.functions.append((f"func_{n}", result, parameters))
        return head, "".join(f"    {line}\n" for line in lines)

    def element(self, scope, write=False):
        """An element of an array, or what a pointer parameter points to; and its type."""
        choices = [(name, t, size) for name, t, size in self.arrays + ([] if write else self.tables)]
        choices += [(name, t, BUFFER) for name, t in scope["pointers"]] * 2
        if not choices:
            return None
        name, t, size = self.r.choice(choices)
        return f"{name}[{self.index(scope, size)}]", t

    def index(self, scope, size):
        r = self.r.random()
        counters = [c for c, limit in scope.get("counters", []) if limit <= size]
        if counters and r < 0.6:
            return self.r.choice(counters)
        if r < 0.75:
            return str(self.r.randrange(size))
        inner = f"(uint32_t){self.expression('uint32_t', 1, scope)}"
        if r < 0.8:
            return f"{size - 1} - ({inner} & {size - 1})"
        return f"{inner} & {size - 1}"

    def leaf(self, t, scope):
        r = self.r.random()
        if r < 0.2:
            return self.constant(t)
        if r < 0.4 and (found := self.element(scope)):
            return f"(({t}){found[0]})"
        pool = scope["values"] + (self.scalars if r < 0.55 else [])
        if not pool:
            pool = self.scalars
        return f"(({t}){self.r.choice(pool)[0]})"

    def expression(self, t, depth, scope):
        if depth <= 0 or self.r.random() < 0.3:
            return self.leaf(t, scope)
        u = "uint64_t" if width(t) == 64 else "uint32_t"
        a, b = self.expression(t, depth - 1, scope), self.expression(t, depth - 1, scope)
        kind = self.r.randrange(13)
        if kind < 3:
            return f"(({t})(({u}){a} {self.r.choice('+-*')} ({u}){b}))"
        if kind == 3:
            return f"(({t})(({u}){a} {self.r.choice('&|^')} ({u}){b}))"
        if kind == 4:       # division by a constant, which compilers turn into a multiplication
            d = self.r.choice([2, 3, 5, 7, 10, 11, 16, 100, 641, 1000, 65537, -3, -7, -8, -100])
            d = f"(({t}){d % (1 << 64)}UL)"
            return f"(({t})((({t}){d} == 0 || ({t}){d} == ({t})-1) ? {a} : {a} {self.r.choice('/%')} {d}))"
        if kind == 5:       # shifts; a signed value goes right with its sign
            count = f"(((uint32_t){b}) & {width(t) - 1})"
            if self.r.random() < 0.5:
                count = str(self.r.randrange(width(t)))
            if self.r.random() < 0.5:
                return f"(({t})(({u}){a} << {count}))"
            return f"(({t})({a} >> {count}))"
        if kind == 6:
            other = self.type()
            x, y = self.expression(other, depth - 1, scope), self.expression(other, depth - 1, scope)
            return f"(({t})({x} {self.r.choice(['<', '<=', '>', '>=', '==', '!='])} {y}))"
        if kind == 7:
            return f"(({t})({self.condition(depth - 1, scope)} ? {a} : {b}))"
        if kind == 8:       # a detour through a narrower type
            narrow = self.r.choice([x for x in TYPES if width(x) <= width(t)])
            return f"(({t})({narrow}){a})"
        if kind == 9:
            x, y = self.expression(t, 0, scope), self.expression(t, 0, scope)
            return f"(({t})({x} {self.r.choice('<>')} {y} ? {x} : {y}))"
        if kind == 10:
            return f"(({t})(0 - ({u}){a}))" if self.r.random() < 0.5 else f"(({t})~({u}){a})"
        if kind == 11:      # a rotation
            n = self.r.randrange(1, width(t))
            x = f"(({t if t.startswith('u') else 'u' + t}){a})"
            return f"(({t})((({u}){x} << {n}) | ({x} >> {width(t) - n})))"
        return f"(({t})(({u}){a} + ({u}){b}))"

    def condition(self, depth, scope):
        t = self.type()
        r = self.r.random()
        a = self.expression(t, depth, scope)
        if r < 0.1:
            return f"(((uint32_t){a} >> ((uint32_t){self.leaf(t, scope)} & 31)) & 1)"
        if r < 0.18 and depth > 0:
            return f"({self.condition(depth - 1, scope)} {self.r.choice(['&&', '||'])} {self.condition(depth - 1, scope)})"
        if r < 0.28:        # in a range
            low, n = self.r.randint(-5, 100), self.r.randint(1, 30)
            return f"((uint64_t){a} - {low % (1 << 64)}UL < {n}UL)"
        if r < 0.36:        # one of a few
            values = self.r.sample(range(40), 3)
            return "(" + " || ".join(f"{a} == {v}" for v in values) + ")"
        return f"({a} {self.r.choice(['<', '<=', '>', '>=', '==', '!='])} {self.expression(t, depth, scope)})"

    def assignment(self, scope):
        choices = scope["written"] * 2 + self.scalars
        r = self.r.random()
        if r < 0.4 and (found := self.element(scope, write=True)):
            name, t = found
        else:
            name, t = self.r.choice(choices)
        value = self.expression(t, 2, scope)
        if self.r.random() < 0.3:
            u = "uint64_t" if width(t) == 64 else "uint32_t"
            return f"{name} = ({t})(({u}){name} {self.r.choice('+-*^|&')} ({u}){value});"
        return f"{name} = {value};"

    def block(self, scope, depth):
        lines = []
        for _ in range(self.r.randint(1, 3)):
            lines += self.statement(scope, depth)
        return [f"    {line}" for line in lines]

    def statement(self, scope, depth):
        r = self.r.random()
        if depth <= 0 or r < 0.3:
            return [self.assignment(scope)]
        if r < 0.45:
            lines = [f"if ({self.condition(1, scope)}) {{", *self.block(scope, depth - 1), "}"]
            if self.r.random() < 0.5:
                lines += ["else {", *self.block(scope, depth - 1), "}"]
            return lines
        if r < 0.65 and scope["loops"] < 2:
            return self.loop(scope, depth)
        if r < 0.82:
            return self.switch(scope, depth)
        if r < 0.86 and scope["result"] != "void":
            return [f"if ({self.condition(1, scope)}) {{", f"    return {self.expression(scope['result'], 1, scope)};", "}"]
        if r < 0.95 and self.functions and not scope["loops"] and scope["calls"] < 3:
            # Only as a statement of its own, so that nothing depends on the order of evaluation; and the result goes
            # to a local, which the function called cannot change.
            scope["calls"] += 1
            function = self.r.choice(self.functions)
            call = self.call(function, scope) + ";"
            if function[1] == "void":
                return [call]
            name, t = self.r.choice(scope["written"])
            return [f"{name} = ({t}){call}"]
        if scope["loops"]:
            return [f"if ({self.condition(1, scope)}) {{", f"    {self.r.choice(['break', 'continue'])};", "}"]
        return [self.assignment(scope)]

    def loop(self, scope, depth):
        scope["loops"] += 1
        i = f"i_{scope['loops']}"
        size = self.r.choice([2, 4, 8, 16])
        step = self.r.choice([1, 1, 1, 2, 3])
        kind = self.r.randrange(6)
        scope.setdefault("counters", []).append((i, size))
        if kind == 0:
            head = f"for (int32_t {i} = 0; {i} < {size}; {i} += {step}) {{"
        elif kind == 1:
            head = f"for (int32_t {i} = {size - 1}; {i} >= 0; {i} -= {step}) {{"
        elif kind == 2:
            head = f"for (uint64_t {i} = {size}; {i}-- > 0;) {{"
        elif kind == 3:     # a number of rounds that only the run knows
            head = f"for (uint32_t {i} = 0; {i} < (((uint32_t){self.leaf('uint32_t', scope)}) & {size - 1}); {i}++) {{"
        if kind < 4:
            lines = [head, *self.block(scope, depth - 1), "}"]
        elif kind == 4 and (found := self.element(scope)):
            # A search: how far it gets, and where it stopped, both matter.
            name = found[0].split("[")[0]
            t = found[1]
            length = next((s for a, _, s in self.arrays + self.tables if a == name), BUFFER)
            out, out_type = self.r.choice(scope["written"])
            lines = ["{", f"    int32_t {i} = 0;",
                     f"    while ({i} < {length} && {name}[{i}] {self.r.choice(['!=', '<', '>'])} {self.constant(t)}) {i}++;",
                     f"    {out} = ({out_type}){i};", "}"]
        else:
            lines = ["{", f"    uint32_t {i} = 0;", "    do {", *("    " + x for x in self.block(scope, depth - 1)),
                     f"    }} while (++{i} < {size});", "}"]
        scope["counters"].pop()
        scope["loops"] -= 1
        return lines

    def switch(self, scope, depth):
        t = self.r.choice(TYPES)
        value = self.expression(t, 1, scope)
        kind = self.r.randrange(3)
        if kind == 0:       # dense: a table of addresses or of values
            count = self.r.choice([4, 6, 8, 12, 17])
            base = self.r.choice([0, 0, 1, 10, -3, 100])
            values = [base + k for k in range(count) if self.r.random() < 0.9]
            subject = f"(int32_t)(((uint32_t){value}) % {count + 2}) + {base}"
        elif kind == 1:     # sparse: compares
            values = sorted(self.r.sample([-100, -1, 0, 1, 2, 7, 16, 63, 64, 100, 127, 255, 1000, 65536], 5))
            subject = f"(int32_t)({value})"
        else:               # on the value itself
            values = sorted(set(self.r.randint(0, 9) for _ in range(6)))
            subject = f"{value}"
        lines = [f"switch ({subject}) {{"]
        same = self.r.random() < 0.3
        target, target_type = self.r.choice(scope["written"] + self.scalars)
        for v in values or [0]:
            lines.append(f"case {v}:")
            if same:        # only the value differs: compilers make a table of it
                lines += [f"    {target} = {self.constant(target_type)};", "    break;"]
            elif self.r.random() < 0.15:
                continue
            else:
                lines += self.block(scope, depth - 1 if depth > 1 else 0)
                if self.r.random() < 0.85:
                    lines.append("    break;")
        lines += ["default:", *([f"    {target} = {self.constant(target_type)};"] if same else
                                self.block(scope, 0)), "    break;", "}"]
        return lines


def source(seed):
    """The program's text, before preprocessing."""
    made = Shapes(seed)
    text = made.program()
    # The arrays that serve pointer parameters where the program has none of the type.
    spare = [t for t in TYPES if f"g_b{t}" in text]
    return text.replace("#include <stdint.h>\n", "#include <stdint.h>\n" + "".join(
        f"{t} g_b{t}[{BUFFER}];\n" for t in spare))
