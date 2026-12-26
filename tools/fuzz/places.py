"""Functions that put the addresses they are given into variables of their own and get them back in many ways.

The fuzzer's everyday programs keep few addresses in the frame and get them back in plain ways, so what follows an
address through the frame is hardly tried by them. These try it: by a fixed or a computed index, also a negative one
from the middle, through a chosen slot, two at once, by a copy of the whole array, by a pointer that walks up or down,
after turning the address into a number and back, and by an exchange. What is read back is read or written through,
also by a function that is called.

Beside them stand functions in pairs, a caller and one that is called, for what a caller believes of the callee. The
callee keeps the address below a place of its frame whose address it gives away, and another function goes down from
there and reads or writes through it. The caller sets constants beside the variable whose address it hands on, reads
its variable again after the call, or hands on a constant of which the callee reads more than its first text or element.
Every program has a defined meaning.
"""
import random

BUFFER = 96     # characters that a pointer of a function gets in the fuzzer's programs,
AT = 32         # and the place among them that it points to: no function goes further down or up than this leaves room for

HEAD = """#include <stdint.h>
#include <string.h>
char *fz_out;
__attribute__((noinline)) long peek(const char *x) { return x[0] + x[1]; }
__attribute__((noinline)) void poke(char *x, long v) { x[2] = (char)v; }
__attribute__((noinline)) long first(char **v) { return v[0] ? v[0][1] : 7; }
char **fz_down;
long **fz_down_long;
struct { char **a, **b; } fz_held;
__attribute__((noinline)) void through(long v) {
    if (fz_held.a && *fz_held.a) (*fz_held.a)[1] = (char)v;
    if (fz_held.b && *fz_held.b) (*fz_held.b)[2] = (char)v;
}
"""


class Body:
    def __init__(self, r):
        self.r = r
        self.lines = []

    def index(self):
        r = self.r
        return r.choice([str(r.randrange(4)), str(r.randrange(4)), "(n & 3)", "((n & 1) + 1)", "(3 - (n & 3))",
                         "((n >> 1) & 3)"])

    def condition(self):
        return self.r.choice(["(n & 1)", "(n & 2)", "(n > 3)", "(m != 0)", "((n ^ m) & 1)"])

    def pointer(self):
        r = self.r
        base = r.choice(["p", "p", "q"])
        return r.choice([base, base, f"{base} + {r.randrange(1, 12)}", f"({self.condition()} ? p : q)",
                         f"s[{self.index()}]", f"{base} + (n & 7)", f"({base} - {r.randrange(1, 8)})"])

    def use(self, x):
        r = self.r
        k = r.choice(["0", "1", "3", "5", "(n & 7)", "-1"])
        return r.choice([f"v += {x}[{k}];", f"{x}[{k}] = (char)v;", f"v += peek({x});", f"poke({x}, v);",
                         f"v += {x}[{k}];", f"{{ int four; memcpy(&four, {x} + {r.randrange(4)}, 4); v += four; }}"])

    def statement(self):
        r = self.r
        kind = r.choice(["put", "put", "put", "chosen", "middle", "pair", "copy", "down", "up", "use", "use", "use",
                         "number", "exchange", "pick", "lower", "helper", "from_chosen", "from_middle", "twice",
                         "twice", "twice", "twice", "global", "global"])
        if kind == "put":
            return f"s[{self.index()}] = {self.pointer()};"
        if kind == "chosen":
            return f"*({self.condition()} ? &s[{self.index()}] : &s[{self.index()}]) = {self.pointer()};"
        if kind == "middle":
            return f"{{ char **mid = s + 2; mid[(long)(n & 3) - 2] = {self.pointer()}; }}"
        if kind == "pair":
            at = r.randrange(3)
            return f"{{ char *two[2] = {{ {self.pointer()}, {self.pointer()} }}; memcpy(&s[{at}], two, sizeof two); }}"
        if kind == "copy":
            return self.copied()
        if kind == "down":
            return "for (char **w = s + 3; w >= s; w--) if (*w) { %s break; }" % self.use("(*w)")
        if kind == "up":
            return "for (char **w = s; w < s + 4; w++) if (*w) { %s }" % self.use("(*w)")
        if kind == "from_chosen":
            a, b, c = self.index(), self.index(), self.condition()
            return f"{{ char **at = {c} ? &s[{a}] : &s[{b}]; if (*at) {{ {self.use('(*at)')} }} }}"
        if kind == "from_middle":
            return f"{{ char **mid = s + 2; char *x = mid[(long)(n & 3) - 2]; if (x) {{ {self.use('x')} }} }}"
        if kind == "twice":
            # The places themselves are kept, and what is in them is got through them.
            a, b = r.randrange(4), r.randrange(4)
            # Mostly not known when it is compiled, so that both places are really kept, and often by one instruction.
            which = r.choice(["0", "(n & 1)", "(m & 1)", "((n ^ m) & 1)"])
            then = r.choice([f"if (*h[{which}]) {{ {self.use(f'(*h[{which}])')} }}",
                             f"*h[{which}] = {self.pointer()};",
                             f"{{ char **w = h[{which}]; if (w > s && !*w) w--; if (*w) {{ {self.use('(*w)')} }} }}"])
            return f"{{ char **h[2] = {{ s + {a}, s + {b} }}; {then} }}"
        if kind == "global":
            # Two places kept side by side where the whole program sees them, which one instruction can do.
            a, b = r.randrange(4), r.randrange(4)
            return f"fz_held.a = s + {a}; fz_held.b = s + {b}; through(v); fz_held.a = 0; fz_held.b = 0;"
        if kind == "use":
            i = self.index()
            return f"if (s[{i}]) {{ {self.use(f's[{i}]')} }}"
        if kind == "pick":
            a, b, c = self.index(), self.index(), self.condition()
            return f"{{ char *x = {c} ? s[{a}] : s[{b}]; if (x) {{ {self.use('x')} }} }}"
        if kind == "number":
            i = self.index()
            form = r.choice(["(u | 0)", "((u ^ 5) ^ 5)", "((u & ~(uintptr_t)7) + (u & 7))", "((u + 16) - 16)",
                             "(uintptr_t)((uint32_t)u | (u & 0xffffffff00000000ul))"])
            return f"{{ uintptr_t u = (uintptr_t)({self.pointer()}); if (u) s[{i}] = (char *){form}; }}"
        if kind == "exchange":
            i = self.index()
            return (f"{{ char *x = __atomic_exchange_n(&s[{i}], {self.pointer()}, __ATOMIC_SEQ_CST); "
                    f"if (x) {{ {self.use('x')} }} }}")
        if kind == "lower":
            # A frame address below another one, then up again.
            k = r.randrange(1, 3)
            return f"{{ char **low = s + (n & 1); if (low[{k}]) {{ {self.use(f'low[{k}]')} }} }}"
        k = r.randrange(3)
        return f"v += first(s + {r.choice([str(k), '(n & 3)'])});"

    def copied(self):
        i = self.index()
        return f"{{ char *t[4]; memcpy(t, s, sizeof t); if (t[{i}]) {{ {self.use(f't[{i}]')} }} }}"


def function(r, name):
    body = Body(r)
    start = r.choice(["0, 0, 0, 0", "0, 0, 0, 0", "q, 0, 0, 0", "0, p, 0, 0", "0, 0, 0, q"])
    # Few, so that something is left that can still be told of the function.
    lines = [body.statement() for _ in range(r.randrange(0, 4))]
    # Something is put there and something is got back, whatever was drawn.
    lines.insert(0, f"s[{body.index()}] = {r.choice(['p', 'p', 'p + 4'])};")
    i = body.index()
    lines.append(r.choice([
        f"if (s[{i}]) {{ {body.use(f's[{i}]')} }}",
        "for (char **w = s + 3; w >= s; w--) if (*w) { %s break; }" % body.use("(*w)"),
        body.copied(),
        "v += first(s + (n & 3));",
    ]))
    inner = "\n    ".join(lines)
    return (f"long {name}(char *p, char *q, long n, long m) {{\n    char *s[4] = {{ {start} }};\n    long v = 0;\n"
            f"    {inner}\n    return v;\n}}\n")


def kept(r, k, kind, beyond):
    """A function that keeps its pointer below an address that it gives away, and the one that goes down from there.
    Or, one time in three, one that uses the pointer itself. Both with what the callee does at A and B."""
    elem = {"char": "char", "long": "long"}[kind]
    top = 14 if kind == "char" else 2
    a, b = r.randrange(top), r.randrange(1, top + 1)
    if kind == "char" and beyond:
        # One byte in front of the zero and one behind it.
        a, b = r.randrange(8, 16), r.choice([0, 0, 1, 2])
    writes = not beyond and r.random() < 0.4
    name, below = f"keep_{k}", f"below_{k}"

    def use(x):
        if writes:
            return f"{x}[{b}] = ({elem})v; return {x}[{a}];"
        return f"return (long)((unsigned long){x}[{a}] + 3 * (unsigned long){x}[{b}]);"

    if r.random() < 0.34:
        return name, writes, b, f"long {name}({elem} *p, long v) {{ {use('p')} }}\n"
    down = "fz_down" if kind == "char" else "fz_down_long"
    slot, gap = r.randrange(2), r.randrange(1, 3)
    text = (f"__attribute__((noinline)) long {below}(long v) {{ if (!{down}) return 7; {elem} *t = {down}[-{gap}]; "
            f"{use('t')} }}\n"
            f"long {name}({elem} *p, long v) {{\n    {elem} *s[4] = {{ 0, 0, 0, 0 }};\n    s[{slot}] = p;\n"
            f"    {down} = s + {slot + gap};\n    long x = {below}(v);\n    {down} = 0;\n    return x;\n}}\n")
    return name, writes, b, text


def pair(r, k):
    """A caller and what it calls: (text, names of the functions)."""
    shape = r.choice(["constants", "again", "beyond"])
    kind = r.choice(["char", "long"])
    name, writes, b, text = kept(r, k, kind, shape == "beyond")
    names = [name] + ([f"below_{k}"] if f"below_{k}(" in text else [])
    ask = f"ask_{k}"
    number = r.randrange(1, 100)
    if shape == "beyond":
        # A constant that the callee reads beyond its first text, or beyond its first element.
        if kind == "char":
            more = ", ".join(str(r.randrange(1, 100)) for _ in range(8))
            text += (f"const struct {{ char name[8]; char more[8]; }} fz_record_{k} = {{ \"{r.choice(['value', 'ab', 'x', ''])}\", "
                     f"{{ {more} }} }};\n"
                     f"long {ask}(long n, long m) {{ return {name}((char *)fz_record_{k}.name, n & 63); }}\n")
        else:
            values = ", ".join(str(r.randrange(1, 100)) for _ in range(3))
            text += (f"const long fz_table_{k}[3] = {{ {values} }};\n"
                     f"long {ask}(long n, long m) {{ return {name}((long *)fz_table_{k}, n & 63); }}\n")
        return text, names + [ask]
    size, elem = (16, "char") if kind == "char" else (3, "long")
    # Each is set by itself: constants beside the address that goes out, or numbers that the caller was given.
    first = [f"({elem})((unsigned long)n + {i})" for i in range(size)]
    stores = []
    for i in range(size):
        if i and (shape == "constants" or r.random() < 0.3):
            stores.append(f"t[{i}] = {(number + i) % 100};")
        else:
            stores.append(f"t[{i}] = {first[i]};")
    after = r.randrange(size) if not writes else b % size
    text += (f"long {ask}(long n, long m) {{\n    {elem} t[{size}];\n    " + " ".join(stores) +
             f"\n    long x = {name}(t, m & 63);\n")
    if shape == "again" or writes:
        text += f"    return (long)((unsigned long)x * 1000 + (unsigned long)t[{after}]);\n}}\n"
    else:
        text += "    return x;\n}\n"
    return text, names + [ask]


def functions(seed, count=16, pairs=6):
    """The C text and the names of the functions that are to be checked."""
    r = random.Random(f"places {seed}")
    names = [f"place_{k}" for k in range(count)]
    text = HEAD + "".join(function(r, n) for n in names)
    names += ["peek", "poke", "first", "through"]
    for k in range(pairs):
        more, theirs = pair(r, k)
        text += more
        names += theirs
    return text, names


def source(seed):
    """The program's text for the fuzzer, before preprocessing. It makes every function weak, so that none is put into
    another one and the callers have to believe what they are told."""
    text, _ = functions(seed, count=4, pairs=10)
    # The fuzzer's programs have no headers of a C library.
    for old, new in (("__attribute__((noinline)) ", ""), ("#include <string.h>\n", "typedef unsigned long uintptr_t;\n"),
                     ("memcpy(", "__builtin_memcpy(")):
        text = text.replace(old, new)
    return text + "void func_1(void) {}\n"
