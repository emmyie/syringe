"""Make C programs from a seed, without undefined behaviour.

A program is a module of globals and functions. It is kept as a small syntax tree so that it can be printed
under any names (for the renamed variant and for code with made-up names) and changed in known ways (for
planted faults).

How undefined behaviour is avoided, by construction:
  * add, subtract, multiply, negate, left shift and the bit operations are done in uint32_t or uint64_t and then
    converted to the wanted type (the conversion is implementation-defined, and modular in GCC and Clang);
  * shift counts are masked to the width of the type;
  * a divisor is never zero, and a signed MIN / -1 cannot happen;
  * every index is masked to a range that lies inside the object, also for pointers into the middle of an array;
  * every local is initialised where it is declared; all loops have a bounded count;
  * calls stand alone in their statement, and a result never goes where a global says (a call can change globals),
    so evaluation order cannot change a result;
  * a function only calls functions of a lower level, so there is no recursion.
Construction is not proof: the runner also runs every program under the sanitizers.
"""
import copy
import dataclasses

from .common import Rng

TYPES = ("i8", "u8", "i16", "u16", "i32", "u32", "i64", "u64")
BUFFER = 16  # elements a pointer parameter may use
GUARD = 8    # elements before and after them that must stay unchanged


def bits(t):
    return int(t[1:])


def signed(t):
    return t[0] == "i"


def ctype(t):
    return ("int" if signed(t) else "uint") + str(bits(t)) + "_t"


def wide(t):
    return "uint32_t" if bits(t) <= 32 else "uint64_t"


def literal(t, value):
    value &= (1 << bits(t)) - 1
    if signed(t) and value >= 1 << (bits(t) - 1):
        value -= 1 << bits(t)
    if t == "u64":
        return f"{value}ULL"
    if t == "u32":
        return f"{value}U"
    if t == "i64":
        return "(-9223372036854775807LL - 1)" if value == -(1 << 63) else f"{value}LL"
    if t == "i32" and value == -(1 << 31):
        return "(-2147483647 - 1)"
    return f"({ctype(t)}){value}"


# Functions that are outside the module. They log what they are given, so calls to them are observed.
EXTERNS = {
    "ext_note": ("void", "void {}(int32_t, uint64_t);"),
    "ext_get": ("u32", "uint32_t {}(uint32_t);"),
    "ext_peek": ("u32", "uint32_t {}(const void *, uint64_t);"),  # reads all it is handed: the size says how much
    "ext_log": ("void", "void {}(const char *, ...);"),
    "ext_cold": ("void", "void {}(uint32_t) __attribute__((cold));"),
    "ext_poke": ("void", "void {}(void *, uint64_t);"),  # reads and writes all it is handed
}
LOG_FORMATS = (("v=%d\n", ("i32",)), ("%u %u\n", ("u32", "u32")), ("x %lld\n", ("i64",)), ("[%llu:%d]\n", ("u64", "i32")))


@dataclasses.dataclass
class Global:
    key: str
    kind: str          # "scalar", "array" or "ptr"
    type: str
    length: int = 1


@dataclasses.dataclass
class Param:
    key: str
    kind: str          # "val" or "ptr"
    type: str


@dataclasses.dataclass
class Function:
    key: str
    ret: str | None    # a type, "ptr:TYPE", or None for void
    params: list
    level: int
    body: list = dataclasses.field(default_factory=list)
    constants: set = dataclasses.field(default_factory=set)


@dataclasses.dataclass
class Module:
    globals: list
    functions: list

    def function(self, key):
        return next(f for f in self.functions if f.key == key)

    def glob(self, key):
        return next(g for g in self.globals if g.key == key)


# ---------------------------------------------------------------------------------------------------------------
# Generation. Expressions are tuples whose first element is the kind and whose second is the type.

class _FunctionMaker:
    def __init__(self, rng, module, function):
        self.rng, self.module, self.f = rng, module, function
        self.scalars = []          # (key, type): parameters and locals that may be read and written
        self.sources = []          # (lvalue base, type, mask): things that can be indexed
        self.counters = []         # (key, type) of loop counters that are in scope
        self.local_count = 0
        self.local_pointers = []   # (key, type, targets)
        self.written = set()       # parameters, variables and globals that a statement so far has assigned
        self.tested = []           # those that the tests around the statement being made have already looked at

    def new_local(self):
        self.local_count += 1
        return f"{self.f.key}.v{self.local_count}"

    def constant(self, t):
        r = self.rng
        kind = r.weighted([("small", 5), ("edge", 2), ("any", 2)])
        if kind == "small":
            value = r.between(-4 if signed(t) else 0, 20)
        elif kind == "edge":
            top = 1 << (bits(t) - 1)
            value = r.choice([top - 1, top, top + 1, (1 << bits(t)) - 1, 0x55, 0xAA, 100, 1000, 255, 256, 65535])
        else:
            value = r.next()
        value &= (1 << bits(t)) - 1
        self.f.constants.add(value)
        return ("const", t, value)

    def expr(self, t, depth=0):
        r = self.rng
        if depth >= 3 or r.chance(30 + 10 * depth):
            return self.atom(t)
        kind = r.weighted([("bin", 30), ("shift", 8), ("div", 8), ("cmp", 10), ("logic", 3), ("un", 6),
                           ("cast", 10), ("cond", 6)])
        if kind == "bin":
            op = r.choice(["+", "+", "-", "-", "*", "&", "|", "^"])
            left, right = self.expr(t, depth + 1), self.expr(t, depth + 1)
            if left == right:       # x - x and x ^ x are 0 whatever x is
                right = self.constant(t)
            return ("bin", t, op, left, right)
        if kind == "shift":
            return ("shift", t, r.choice(["<<", ">>"]), self.expr(t, depth + 1), self.expr(t, depth + 1))
        if kind == "div":
            form = r.weighted([("const", 5), ("odd", 3), ("negative", 2 if signed(t) else 0)])
            divisor = None
            if form == "const":
                divisor = r.choice([3, 5, 7, 10, 11, 16, 100, 25, 125])
                if signed(t) and r.chance(30):
                    divisor = -divisor
                self.f.constants.add(divisor & ((1 << bits(t)) - 1))
            return ("div", t, r.choice(["/", "%"]), self.expr(t, depth + 1), form,
                    divisor if form == "const" else self.expr(t, depth + 1))
        if kind == "cmp":
            operand = r.choice(TYPES)
            return ("cmp", t, r.choice(["==", "!=", "<", "<=", ">", ">="]), self.expr(operand, depth + 1),
                    self.expr(operand, depth + 1))
        if kind == "logic":
            return ("logic", t, r.choice(["&&", "||"]), self.condition(depth + 1), self.condition(depth + 1))
        if kind == "un":
            return ("un", t, r.choice(["-", "~", "!"]), self.expr(t, depth + 1))
        if kind == "cast":
            return ("cast", t, self.expr(r.choice(TYPES), depth + 1))
        return ("cond", t, self.condition(depth + 1), self.expr(t, depth + 1), self.expr(t, depth + 1))

    def atom(self, t):
        r = self.rng
        kind = r.weighted([("const", 20), ("scalar", 45), ("global", 15), ("element", 20 if self.sources else 0)])
        if kind == "const":
            return self.constant(t)
        if kind == "scalar":
            pool = self.scalars + self.counters
            if pool:
                key, source = r.choice(pool)
                read = ("var", source, key)
                return read if source == t else ("cast", t, read)
        if kind == "element":
            element, source = self.element()
            return element if source == t else ("cast", t, element)
        scalars = [g for g in self.module.globals if g.kind == "scalar"]
        g = r.choice(scalars)
        read = ("glob", g.type, g.key)
        return read if g.type == t else ("cast", t, read)

    def element(self, sources=None):
        """A readable and writable element: (node, its type)."""
        base, t, mask = self.rng.choice(sources or self.sources)
        index = self.index()
        return ("elem", t, base, index, mask), t

    def index(self):
        r = self.rng
        if r.chance(25):
            return ("const", "u32", r.below(16))
        if self.counters and r.chance(45):
            key, t = r.choice(self.counters)
            return ("var", t, key)
        if self.scalars:
            key, t = r.choice(self.scalars)
            return ("var", t, key)
        return ("const", "u32", r.below(16))

    def selector(self):
        """What a switch decides by. It always has something of the test input in it: with constants alone, all
        cases but one would be dead code, where no mistake can show."""
        r = self.rng
        value = self.input("u32", local_arrays=False, untouched=True)
        if r.chance(60):
            return value
        return ("bin", "u32", r.choice(["+", "^"]), value, self.constant("u32"))

    def input(self, t, local_arrays=True, untouched=False):
        """A value that is different from one test input to the next: a parameter, a global or an element. With
        untouched, a parameter or global that nothing has been assigned to yet is preferred: what is left in one
        after "x &= 6" or "x = a < b" takes few values, and a test of it is often decided."""
        r = self.rng
        values = [p for p in self.f.params if p.kind == "val"]
        scalars = [g for g in self.module.globals if g.kind == "scalar"]
        if untouched:
            known = self.written.union(*self.tested)
            values = [p for p in values if p.key not in known] or values
            scalars = [g for g in scalars if g.key not in known] or scalars
        # A local array holds constants: it does not count where the value has to vary.
        elements = [s for s in self.sources if local_arrays or s[0][0] in ("garr", "gptr")
                    or (s[0][0] == "name" and any(p.key == s[0][1] for p in self.f.params))]
        kind = r.weighted([("param", 55 if values else 0), ("global", 20), ("element", 25 if elements else 0)])
        if kind == "param":
            p = r.choice(values)
            node, source = ("var", p.type, p.key), p.type
        elif kind == "global":
            g = r.choice(scalars)
            node, source = ("glob", g.type, g.key), g.type
        else:
            node, source = self.element(elements)
        return node if source == t else ("cast", t, node)

    def condition(self, depth=0):
        """A test that real inputs can make both true and false, most of the time."""
        r = self.rng
        t = r.choice(TYPES)
        kind = r.weighted([("compare", 40), ("bit", 25), ("few", 20), ("any", 15)])
        # What is tested always has something of the test input in it. A test on values computed from constants
        # alone is decided before the program runs, and code behind it is never checked.
        tested = lambda: self.varied(t, depth)
        if kind == "bit":
            bit = ("const", "u32", 1 << r.below(5))
            return ("bin", "u32", "&", ("cast", "u32", tested()), bit)
        if kind == "few":
            masked = ("masked", "u32", tested(), 3)
            return ("cmp", "i32", r.choice(["==", "!=", "<"]), masked, ("const", "u32", r.between(1, 2)))
        left, right = tested(), self.expr(t, depth + 1)
        for _ in range(4):
            if left != right:
                break
            right = self.atom(t)
        op = r.choice(["==", "!=", "<", "<=", ">", ">="] if kind == "any" else ["<", "<=", ">", ">=", "!="])
        # Nothing is below the smallest value of a type or above the largest: such a test is decided as well.
        low = 1 << (bits(t) - 1) if signed(t) else 0
        if right[0] == "const" and right[2] in (low, (low - 1) % (1 << bits(t))):
            right = ("const", t, r.between(1, 20))
        return ("cmp", "i32", op, left, right)

    def varied(self, t, depth=0):
        """A value that no constant can take the variation out of."""
        r = self.rng
        value = self.input(t, untouched=True)
        if r.chance(25):
            other = self.expr(t, max(depth, 1) + 1)
            if other != value:
                value = ("bin", t, r.choice(["+", "^"]), value, other)
        return value

    def target(self):
        """Something to assign to: (node, type)."""
        r = self.rng
        kind = r.weighted([("local", 45), ("global", 30), ("element", 25 if self.sources else 0)])
        if kind == "local" and self.scalars:
            key, t = r.choice(self.scalars)
            self.written.add(key)
            return ("var", t, key), t
        if kind == "element":
            return self.element()
        g = r.choice([g for g in self.module.globals if g.kind == "scalar"])
        self.written.add(g.key)
        return ("glob", g.type, g.key), g.type

    def result_target(self):
        """Where the result of a call goes. Not to an element: which one that is may depend on a global that the call
        changes, and C does not say which of the two is looked at first."""
        node, t = self.target()
        if node[0] == "elem":
            node, t = ("var", self.scalars[0][1], self.scalars[0][0]), self.scalars[0][1]
        return node, t

    def pointer_to_sixteen(self, t):
        """Expressions that point to at least BUFFER elements of type t."""
        found = [("addr", g.key, 0) for g in self.module.globals if g.kind == "array" and g.type == t and g.length >= BUFFER]
        found += [("name", p.key) for p in self.f.params if p.kind == "ptr" and p.type == t]
        found += [("name", base[1]) for base, source, mask in self.sources if base[0] == "larr" and source == t]
        return found

    def address(self):
        """A pointer to something that an outside function may read and write: an element of an array, what a
        pointer parameter points to, or a variable of this function."""
        r = self.rng
        arrays = [("addr", g.key, r.below(g.length)) for g in self.module.globals if g.kind == "array"]
        pointers = [("name", p.key) for p in self.f.params if p.kind == "ptr"]
        locals_ = [("name", base[1]) for base, _, _ in self.sources if base[0] == "larr"]
        variables = [("addr_of", key) for key, _ in self.scalars]
        groups = [(arrays, 30), (pointers, 30), (locals_, 15), (variables, 25)]
        return r.choice(r.weighted([(group, weight if group else 0) for group, weight in groups]))

    def under(self, test, budget, depth, in_loop):
        """A block that runs only as test says. A test inside it of the same value is often decided by that: in
        "case 3" of a switch on x & 7, x & 3 is 3."""
        self.tested.append({node[2] for node in _walk(test) if node[0] in ("var", "glob")})
        body = self.block(budget, depth, in_loop)
        self.tested.pop()
        return body

    def block(self, budget, depth, in_loop):
        return [s for _ in range(budget) for s in [self.statement(depth, in_loop)] if s is not None]

    def statement(self, depth, in_loop):
        r = self.rng
        callees = [f for f in self.module.functions if f.level < self.f.level]
        kind = r.weighted([
            ("assign", 30), ("compound", 12), ("if", 14), ("for", 8 if depth < 2 else 0),
            ("while", 4 if depth < 2 else 0), ("dowhile", 3 if depth < 2 else 0), ("switch", 7 if depth < 2 else 0),
            ("call", 12 if callees and depth < 2 else 0), ("ext", 9), ("ptrloop", 4 if depth < 2 else 0),
            ("setptr", 5), ("jump", 6 if in_loop else 0), ("return", 3 if depth else 0),
            ("cold", 3 if depth < 2 else 0)])
        if kind == "assign":
            node, t = self.target()
            value = self.expr(t)
            # A variable that holds a constant makes every later test of it a decided one.
            if not any(part[0] in ("var", "glob", "elem") for part in _walk(value)):
                value = ("bin", t, "^", value, self.input(t))
            return ("assign", node, value)
        if kind == "compound":
            node, t = self.target()
            # In a loop, "^" takes itself back every second time and "|" and "&" change nothing after the first:
            # a loop that ran the wrong number of times would leave the same behind.
            ops = ["+", "-"] if in_loop else ["+", "-", "*", "^", "|", "&"]
            return ("assign", node, ("bin", t, r.choice(ops), node, self.expr(t, 1)))
        if kind == "if":
            condition = self.condition()
            yes = self.under(condition, r.between(1, 3), depth + 1, in_loop)
            no = self.under(condition, r.between(1, 2), depth + 1, in_loop) if r.chance(45) else []
            return ("if", condition, yes, no)
        if kind in ("for", "while", "dowhile"):
            counter = self.new_local()
            # A do-while that goes round once tests nothing, and a computed limit is easily 0 every time, as that
            # of (x * 256) & 15 is: a limit that is not written down comes straight from the input.
            limit = ("const", "u32", r.between(2 if kind == "dowhile" else 1, 12)) if r.chance(50) \
                else ("masked", "u32", self.input("u32", local_arrays=False, untouched=True), 15)
            self.counters.append((counter, "u32"))
            body = self.block(r.between(1, 3), depth + 1, True)
            self.counters.pop()
            return (kind, counter, limit, body)
        if kind == "switch":
            selector = self.selector()
            dense = r.chance(70)
            # Sparse case values are reached through a selector that only takes those eight values.
            values = list(range(8)) if dense else [(i * i * 1009 + 3) for i in range(8)]
            if not dense:
                selector = ("spread", "u32", selector)
            r.shuffle(values)
            cases = []
            for value in sorted(values[:r.between(3, 7)]):
                self.f.constants.add(value)
                cases.append((value, self.under(selector, r.between(1, 2), depth + 1, False), r.chance(20)))
            default = self.under(selector, 1, depth + 1, False) if r.chance(75) else []
            return ("switch", selector, 7 if dense else None, cases, default)
        if kind == "call":
            callee = r.choice(callees)
            args = []
            for p in callee.params:
                if p.kind == "val":
                    args.append(self.expr(p.type, 1))
                else:
                    choices = self.pointer_to_sixteen(p.type)
                    if not choices:
                        return None
                    args.append(r.choice(choices))
            result = None
            if callee.ret and not callee.ret.startswith("ptr:"):
                result = self.result_target()
            elif callee.ret:
                t = callee.ret[4:]
                node, target = self.result_target()
                return ("callptr", callee.key, args, node, target, self.index())
            return ("call", callee.key, args, result)
        if kind == "ext":
            which = r.choice(["ext_note", "ext_get", "ext_peek", "ext_log", "ext_poke", "ext_poke"])
            if which == "ext_poke":
                return ("ext", which, [self.address()], None)
            if which == "ext_note":
                return ("ext", which, [self.expr("i32", 1), self.expr("u64", 1)], None)
            if which == "ext_get":
                return ("ext", which, [self.expr("u32", 1)], self.result_target())
            if which == "ext_peek":
                return ("ext", which, [self.address()], self.result_target())
            text, types = r.choice(LOG_FORMATS)
            return ("ext", which, [("string", text)] + [self.expr(t, 1) for t in types], None)
        if kind == "ptrloop":
            base, t, mask = r.choice([s for s in self.sources if s[2] == 15] or [(None, None, None)])
            if base is None:
                return None
            accumulator = r.choice(self.scalars) if self.scalars else None
            if accumulator is None:
                return None
            return ("ptrloop", self.new_local(), base, t, r.choice(["+", "-", "^", "*"]), self.expr(t, 2),
                    ("var", accumulator[1], accumulator[0]))
        if kind == "setptr":
            targets = [g for g in self.module.globals if g.kind == "ptr"]
            own = self.local_pointers
            pick = r.choice([("glob", g.key, g.type) for g in targets] + [("local", k, t) for k, t, _ in own])
            arrays = [g for g in self.module.globals if g.kind == "array" and g.type == pick[2] and g.length >= BUFFER]
            if not arrays:
                return None
            return ("setptr", pick[0], pick[1], r.choice(arrays).key, self.index())
        if kind == "jump":
            return ("if", self.condition(), [(r.choice(["break", "continue"]),)], [])
        if kind == "return":
            return ("if", self.condition(), [("return", self.return_value())], [])
        # cold: a branch that the compiler is told is rare, with a call to a cold function.
        value = r.below(16)
        self.f.constants.add(value)
        selector = ("masked", "u32", self.selector(), 15)
        body = [("ext", "ext_cold", [self.expr("u32", 1)], None)] \
            + self.under(selector, r.between(1, 3), depth + 2, in_loop)
        return ("cold", selector, value, body)

    def return_value(self):
        if self.f.ret is None:
            return None
        if self.f.ret.startswith("ptr:"):
            t = self.f.ret[4:]
            arrays = [g for g in self.module.globals if g.kind == "array" and g.type == t and g.length >= BUFFER]
            return ("addr_index", self.rng.choice(arrays).key, self.index(), 15)
        return self.expr(self.f.ret, 1)

    def make(self):
        r, f = self.rng, self.f
        for p in f.params:
            if p.kind == "val":
                self.scalars.append((p.key, p.type))
            else:
                self.sources.append((("name", p.key), p.type, 15))
        for g in self.module.globals:
            if g.kind == "array":
                self.sources.append((("garr", g.key), g.type, g.length - 1))
            elif g.kind == "ptr":
                # A global pointer points at most 7 elements into an array of 16 or more.
                self.sources.append((("gptr", g.key), g.type, 7))
        declarations = []
        for _ in range(r.between(2, 4)):
            key, t = self.new_local(), r.choice(TYPES)
            init = self.input(t)
            if r.chance(20):
                init = ("bin", t, "^", init, self.constant(t))
            declarations.append(("decl", key, t, init))
            self.scalars.append((key, t))
        if r.chance(45):
            key, t = self.new_local(), r.choice(TYPES)
            declarations.append(("larr", key, t, [self.constant(t) for _ in range(BUFFER)]))
            self.sources.append((("larr", key), t, 15))
        if r.chance(40):
            targets = [g for g in self.module.globals if g.kind == "array" and g.length >= BUFFER]
            g = r.choice(targets)
            key = self.new_local()
            declarations.append(("lptr", key, g.type, g.key, self.index()))
            self.local_pointers.append((key, g.type, g.key))
            self.sources.append((("name", key), g.type, 7))
        body = self.block(r.between(4, 9), 0, False)
        value = None
        if f.ret is not None:
            value = self.return_value()
            if not f.ret.startswith("ptr:"):
                # Mix the locals into the result, so that their computation is not dead.
                for key, t in self.scalars[:6]:
                    read = ("var", t, key)
                    value = ("bin", f.ret, r.choice(["+", "^"]), value, read if t == f.ret else ("cast", f.ret, read))
        f.body = declarations + body + [("return", value)]


def generate(seed, function_count):
    rng = Rng(seed)
    globals_ = []

    def add_global(kind, t, length=1):
        globals_.append(Global(f"g{len(globals_)}", kind, t, length))

    scalar_types = list(TYPES)
    rng.shuffle(scalar_types)
    for t in scalar_types[:rng.between(4, 6)]:
        add_global("scalar", t)
    array_types = list(TYPES)
    rng.shuffle(array_types)
    big = array_types[:rng.between(2, 3)]
    for t in big:
        add_global("array", t, rng.choice([16, 16, 32]))
    add_global("array", array_types[3], rng.choice([4, 8]))
    for t in big[:rng.between(1, 2)]:
        add_global("ptr", t)
    module = Module(globals_, [])

    for number in range(function_count):
        share = number * 100 // function_count
        level = 0 if share < 40 else 1 if share < 75 else 2
        key = f"f{number}"
        params = []
        value_count = rng.weighted([(0, 1), (1, 3), (2, 4), (3, 4), (4, 2), (6, 1), (7, 1), (8, 1)])
        for i in range(value_count):
            params.append(Param(f"{key}.p{i}", "val", rng.choice(TYPES)))
        for i in range(rng.weighted([(0, 50), (1, 35), (2, 15)])):
            params.insert(rng.below(len(params) + 1), Param(f"{key}.q{i}", "ptr", rng.choice(big)))
        ret = rng.weighted([("value", 78), (None, 14), ("pointer", 8)])
        if ret == "value":
            ret = rng.choice(TYPES)
        elif ret == "pointer":
            ret = "ptr:" + rng.choice(big)
        function = Function(key, ret, params, level)
        _FunctionMaker(rng, module, function).make()
        module.functions.append(function)
    return module


# ---------------------------------------------------------------------------------------------------------------
# Printing

class Names:
    """The C identifier of every key. Keys without a given name get a plain one."""

    def __init__(self, given=None):
        self.given = given or {}

    def __call__(self, key):
        if key in self.given:
            return self.given[key]
        if key.startswith("ext_"):
            return key
        return key.replace(".", "_")


def renamed_names(module, seed):
    """Random identifiers for everything that has a symbol."""
    rng = Rng(seed + "|names")
    given, used = {}, set()
    for key in [g.key for g in module.globals] + [f.key for f in module.functions] + list(EXTERNS):
        while True:
            name = "".join(rng.choice("abcdefghjkmnpqrstuvwxyz") for _ in range(3)) + f"_{rng.below(100000)}"
            if name not in used:
                break
        used.add(name)
        given[key] = name
    return Names(given)


def _quote(text):
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


class _Printer:
    def __init__(self, module, names):
        self.module, self.n = module, names

    def expr(self, e):
        kind = e[0]
        if kind == "string":
            return _quote(e[1])
        if kind == "name":
            return self.n(e[1])
        if kind == "addr":
            return f"&{self.n(e[1])}[{e[2]}]"
        if kind == "addr_of":
            return f"&{self.n(e[1])}"
        if kind == "addr_index":
            return f"&{self.n(e[1])}[(uint32_t){self.expr(e[2])} & {e[3]}u]"
        if kind == "addr_next":
            return f"(&{self.n(e[1])}[(uint32_t){self.expr(e[2])} & {e[3]}u] + 1)"
        t = e[1]
        c = ctype(t)
        if kind == "const":
            return literal(t, e[2])
        if kind == "var":
            return self.n(e[2])
        if kind == "glob":
            return self.n(e[2])
        if kind == "elem":
            return f"{self.n(e[2][1])}[(uint32_t){self.expr(e[3])} & {e[4]}u]"
        if kind == "spread":
            low = f"((uint32_t){self.expr(e[2])} & 7u)"
            return f"({low} * {low} * 1009u + 3u)"
        if kind == "masked":
            return f"((uint32_t){self.expr(e[2])} & {e[3]}u)"
        if kind == "bin":
            w = wide(t)
            return f"({c})(({w}){self.expr(e[3])} {e[2]} ({w}){self.expr(e[4])})"
        if kind == "shift":
            count = f"((uint32_t){self.expr(e[4])} & {bits(t) - 1}u)"
            if e[2] == "<<":
                return f"({c})(({wide(t)}){self.expr(e[3])} << {count})"
            return f"({c})(({c}){self.expr(e[3])} >> {count})"
        if kind == "div":
            left, form, right = self.expr(e[3]), e[4], e[5]
            if form == "const":
                divisor = str(right) if not (t == "u64") else f"{right}ULL"
                divisor = f"({c}){divisor}"
            elif form == "odd":
                divisor = f"({c})(({self.expr(right)} & 126) | 1)"
            else:
                divisor = f"({c})(-3 - (int)({self.expr(right)} & 7))"
            return f"({c})(({c}){left} {e[2]} {divisor})"
        if kind == "cmp":
            return f"({c})({self.expr(e[3])} {e[2]} {self.expr(e[4])})"
        if kind == "logic":
            return f"({c})({self.expr(e[3])} {e[2]} {self.expr(e[4])})"
        if kind == "un":
            if e[2] == "-":
                return f"({c})(0u - ({wide(t)}){self.expr(e[3])})"
            if e[2] == "~":
                return f"({c})(~({wide(t)}){self.expr(e[3])})"
            return f"({c})(!{self.expr(e[3])})"
        if kind == "cast":
            return f"(({c}){self.expr(e[2])})"
        if kind == "cond":
            return f"({c})({self.expr(e[2])} ? {self.expr(e[3])} : {self.expr(e[4])})"
        raise AssertionError(kind)

    def size_handed(self, address):
        """How many bytes an outside function may use at an address: all of the object, or of what follows in it."""
        kind, key = address[0], address[1]
        if kind == "addr":
            return f"{self.module.glob(key).length - address[2]} * sizeof *{self.n(key)}"
        if kind == "addr_of":
            return f"sizeof {self.n(key)}"
        if kind == "name":      # a local array or a pointer parameter: either has this many elements
            return f"{BUFFER} * sizeof *{self.n(key)}"
        raise AssertionError(kind)

    def block(self, statements, indent):
        return "".join(self.statement(s, indent) for s in statements)

    def statement(self, s, indent):
        pad = "    " * indent
        kind = s[0]
        n, x = self.n, self.expr
        if kind == "decl":
            return f"{pad}{ctype(s[2])} {n(s[1])} = {x(s[3])};\n"
        if kind == "larr":
            return f"{pad}{ctype(s[2])} {n(s[1])}[{len(s[3])}] = {{{', '.join(map(x, s[3]))}}};\n"
        if kind == "lptr":
            return f"{pad}{ctype(s[2])} *{n(s[1])} = &{n(s[3])}[(uint32_t){x(s[4])} & 7u];\n"
        if kind == "assign":
            return f"{pad}{x(s[1])} = {x(s[2])};\n"
        if kind == "if":
            text = f"{pad}if ({x(s[1])}) {{\n{self.block(s[2], indent + 1)}{pad}}}"
            if s[3]:
                text += f" else {{\n{self.block(s[3], indent + 1)}{pad}}}"
            return text + "\n"
        if kind == "for":
            i = n(s[1])
            return f"{pad}for (uint32_t {i} = 0; {i} < {x(s[2])}; {i}++) {{\n{self.block(s[3], indent + 1)}{pad}}}\n"
        if kind == "while":
            i = n(s[1])
            return (f"{pad}{{\n{pad}    uint32_t {i} = {x(s[2])};\n{pad}    while ({i} != 0u) {{\n"
                    f"{pad}        {i}--;\n{self.block(s[3], indent + 2)}{pad}    }}\n{pad}}}\n")
        if kind == "dowhile":
            i = n(s[1])
            return (f"{pad}{{\n{pad}    uint32_t {i} = 0;\n{pad}    uint32_t {i}_end = {x(s[2])};\n{pad}    do {{\n"
                    f"{self.block(s[3], indent + 2)}{pad}    }} while (++{i} < {i}_end);\n{pad}}}\n")
        if kind == "switch":
            selector = x(s[1]) if s[2] is None else f"{x(s[1])} & {s[2]}u"
            text = f"{pad}switch ({selector}) {{\n"
            for value, body, falls in s[3]:
                text += f"{pad}case {value}u:\n{self.block(body, indent + 1)}"
                text += f"{pad}    /* fall through */\n" if falls else f"{pad}    break;\n"
            return text + f"{pad}default:\n{self.block(s[4], indent + 1)}{pad}    break;\n{pad}}}\n"
        if kind == "call":
            call = f"{n(s[1])}({', '.join(map(x, s[2]))})"
            if s[3] is None:
                return f"{pad}{call};\n"
            node, t = s[3]
            return f"{pad}{x(node)} = ({ctype(t)}){call};\n"
        if kind == "callptr":
            _, callee, args, node, t, index = s
            call = f"{n(callee)}({', '.join(map(x, args))})"
            # The result points somewhere inside an array of 16 or more: read the element it points to.
            return f"{pad}{x(node)} = ({ctype(t)}){call}[0];\n"
        if kind == "ext":
            given = list(map(x, s[2]))
            if s[1] in ("ext_peek", "ext_poke"):
                given.append(self.size_handed(s[2][0]))
            call = f"{n(s[1])}({', '.join(given)})"
            if s[3] is None:
                return f"{pad}{call};\n"
            node, t = s[3]
            return f"{pad}{x(node)} = ({ctype(t)}){call};\n"
        if kind == "ptrloop":
            _, key, base, t, op, operand, accumulator = s
            q, c, w = n(key), ctype(t), wide(t)
            acc, at = x(accumulator), accumulator[1]
            start = n(base[1])
            return (f"{pad}for ({c} *{q} = &{start}[0]; {q} != &{start}[0] + 16; ++{q}) {{\n"
                    f"{pad}    *{q} = ({c})(({w})*{q} {op} ({w}){x(operand)});\n"
                    f"{pad}    {acc} = ({ctype(at)})(({wide(at)}){acc} + ({wide(at)})*{q});\n{pad}}}\n")
        if kind == "setptr":
            _, _, pointer, array, index = s
            return f"{pad}{n(pointer)} = &{n(array)}[(uint32_t){x(index)} & 7u];\n"
        if kind in ("break", "continue"):
            return f"{pad}{kind};\n"
        if kind == "return":
            return f"{pad}return;\n" if s[1] is None else f"{pad}return {x(s[1])};\n"
        if kind == "cold":
            return f"{pad}if (__builtin_expect({x(s[1])} == {s[2]}u, 0)) {{\n{self.block(s[3], indent + 1)}{pad}}}\n"
        if kind == "raw":
            text = s[1]
            for i in reversed(range(len(s[2]))):
                text = text.replace(f"${i}", n(s[2][i]))
            return f"{pad}{text}\n"
        raise AssertionError(kind)

    def signature(self, f):
        params = ", ".join(f"{ctype(p.type)} {'*' if p.kind == 'ptr' else ''}{self.n(p.key)}" for p in f.params) or "void"
        if f.ret is None:
            head = "void "
        elif f.ret.startswith("ptr:"):
            head = ctype(f.ret[4:]) + " *"
        else:
            head = ctype(f.ret) + " "
        return f"{head}{self.n(f.key)}({params})"

    def function(self, f):
        return f"{self.signature(f)}\n{{\n{self.block(f.body, 1)}}}\n"

    def global_declaration(self, g):
        if g.kind == "scalar":
            return f"{ctype(g.type)} {self.n(g.key)}"
        if g.kind == "array":
            return f"{ctype(g.type)} {self.n(g.key)}[{g.length}]"
        return f"{ctype(g.type)} *{self.n(g.key)}"


def _walk(value):
    """Every tuple in a tree."""
    if isinstance(value, tuple):
        yield value
    if isinstance(value, (tuple, list)):
        for item in value:
            yield from _walk(item)


def constants_in(f):
    """Every number that is written in a function: literals, switch cases, divisors, masks."""
    found = set()
    for node in _walk(f.body):
        kind = node[0]
        if kind == "const":
            found.add(node[2])
        elif kind == "masked":
            found.add(node[3])
        elif kind == "div" and node[4] == "const":
            found.add(node[5] & ((1 << bits(node[1])) - 1))
        elif kind == "switch":
            found.update(value for value, _, _ in node[3])
        elif kind == "cold":
            found.add(node[2])
        elif kind in ("for", "while", "dowhile") and node[2][0] == "const":
            found.add(node[2][2])
    return found


def used_keys(module, f):
    """The globals, functions and externs that a function refers to."""
    text_keys = set()
    for node in _walk(f.body):
        for part in node:
            if isinstance(part, str):
                text_keys.add(part)
    globals_ = [g for g in module.globals if g.key in text_keys]
    callees = [c for c in module.functions if c.key in text_keys and c.key != f.key]
    externs = [e for e in EXTERNS if e in text_keys]
    return globals_, callees, externs


def module_source(module, names, order_seed=None):
    """The whole translation unit. With order_seed, functions and globals are defined in another order."""
    p = _Printer(module, names)
    globals_, functions = list(module.globals), list(module.functions)
    if order_seed is not None:
        rng = Rng(order_seed)
        rng.shuffle(globals_)
        rng.shuffle(functions)
    out = ["#include <stdint.h>\n"]
    out += [signature.format(names(key)) + "\n" for key, (_, signature) in EXTERNS.items()]
    out += [f"{p.global_declaration(g)};\n" for g in globals_]
    out += [f"{p.signature(f)};\n" for f in functions]
    out += ["\n" + p.function(f) for f in functions]
    return "".join(out)


def function_source(module, f, names, extra_comment=""):
    """One function as a self-contained piece of C: what a perfect engine could answer."""
    p = _Printer(module, names)
    globals_, callees, externs = used_keys(module, f)
    out = ["#include <stdint.h>\n"]
    out += [EXTERNS[key][1].format(names(key)) + "\n" for key in externs]
    out += [f"extern {p.global_declaration(g)};\n" for g in globals_]
    out += [f"{p.signature(c)};\n" for c in callees]
    out.append(extra_comment + p.function(f))
    return "".join(out)


# ---------------------------------------------------------------------------------------------------------------
# Changes for planted faults

# Each of these changes what a function does on every input that it returns from, so it can never be a change
# without effect. (The write outside the buffer is the exception: see README.)
CERTAIN_FAULTS = ("flip_return", "change_global", "change_memory", "overrun", "extra_call")


def _before_returns(statements, extra, change_value):
    out = []
    for s in statements:
        if s[0] == "return":
            out += [*extra, ("return", change_value(s[1]) if change_value and s[1] is not None else s[1])]
            continue
        parts = list(s)
        if s[0] == "if":
            parts[2], parts[3] = _before_returns(s[2], extra, change_value), _before_returns(s[3], extra, change_value)
        elif s[0] in ("for", "while", "dowhile", "cold"):
            parts[3] = _before_returns(s[3], extra, change_value)
        elif s[0] == "switch":
            parts[3] = [(v, _before_returns(b, extra, change_value), falls) for v, b, falls in s[3]]
            parts[4] = _before_returns(s[4], extra, change_value)
        out.append(tuple(parts))
    return out


def certain_fault(module, f, kind):
    """A copy of f with a fault that is certain to change behaviour, or None if f cannot carry it."""
    f = copy.deepcopy(f)
    extra, change = [], None
    if kind == "flip_return":
        if f.ret is None:
            return None
        if f.ret.startswith("ptr:"):
            return _flip_pointer(f)
        change = lambda v: ("bin", f.ret, "^", v, ("const", f.ret, 1))
    elif kind == "change_global":
        g = next(g for g in module.globals if g.kind == "scalar")
        read = ("glob", g.type, g.key)
        extra = [("assign", read, ("bin", g.type, "^", read, ("const", g.type, 1)))]
    elif kind in ("change_memory", "overrun"):
        p = next((p for p in f.params if p.kind == "ptr"), None)
        if p is None:
            return None
        at = 0 if kind == "change_memory" else BUFFER
        text = f"$0[{at}] = ({ctype(p.type)})($0[{at}] ^ 1);"
        keys = (p.key,)
        if kind == "change_memory":
            # A test sometimes passes a global array as the pointer. Then leave it alone, so that this fault can
            # only be seen by looking at the memory behind the pointer, not at the globals.
            arrays = [g.key for g in module.globals if g.kind == "array" and g.type == p.type and g.length >= BUFFER]
            keys += tuple(arrays)
            if arrays:
                outside = " && ".join(f"(uintptr_t)$0 - (uintptr_t)${i + 1} >= sizeof ${i + 1}" for i in range(len(arrays)))
                text = f"if ({outside}) {text}"
        extra = [("raw", text, keys)]
    elif kind == "extra_call":
        extra = [("ext", "ext_note", [("const", "i32", 12345), ("const", "u64", 67890)], None)]
    else:
        raise AssertionError(kind)
    f.body = _before_returns(f.body, extra, change)
    return f


def end_by_neighbour(module, f, array, neighbour):
    """A copy of f that also walks a global array, and takes for its end the global that lies right behind it in one
    build of the program: right there, and wrong C. The arguments are keys."""
    f = copy.deepcopy(f)
    g = next(g for g in module.globals if g.key == array)
    text = ("{ uint32_t n = 0; for (uintptr_t q = (uintptr_t)$0; q != (uintptr_t)&$1 && n < 4096u; q += sizeof *$0) "
            f"n++; if (n != {g.length}u) __builtin_trap(); }}")
    f.body = [("raw", text, (array, neighbour)), *f.body]
    return f


def _flip_pointer(f):
    """Return a pointer one element further: &a[i] becomes &a[i + 1]."""
    def move(value):
        if value[0] == "addr_index":
            return ("addr_next", value[1], value[2], value[3])
        return value
    f.body = _before_returns(f.body, [], move)
    return f


def subtle_faults(module, f):
    """One-token changes. Some of them may not change behaviour at all. Yields (description, changed function)."""
    swaps = {"+": "-", "-": "+", "*": "+", "&": "|", "|": "&", "^": "|", "<": "<=", "<=": "<", ">": ">=", ">=": ">",
             "==": "!=", "!=": "==", "&&": "||", "||": "&&", "<<": ">>", ">>": "<<", "/": "%", "%": "/"}
    sites = []

    def visit(value, path):
        if isinstance(value, tuple) and value:
            kind = value[0]
            if kind in ("bin", "shift", "cmp", "logic", "div"):
                sites.append((path, "operator"))
            elif kind == "const" and value[1] in TYPES:
                sites.append((path, "constant"))
            elif kind == "if":
                sites.append((path, "branch"))
            elif kind == "assign":
                sites.append((path, "drop"))
            elif kind == "ext":
                sites.append((path, "drop"))
        if isinstance(value, (tuple, list)):
            for i, item in enumerate(value):
                visit(item, path + (i,))

    visit(f.body, ())

    def replace(tree, path, change):
        if not path:
            return change(tree)
        items = list(tree)
        items[path[0]] = replace(items[path[0]], path[1:], change)
        return tuple(items) if isinstance(tree, tuple) else items

    changes = {
        "operator": lambda n: n[:2] + (swaps[n[2]],) + n[3:],
        "constant": lambda n: (n[0], n[1], (n[2] + 1) & ((1 << bits(n[1])) - 1)),
        "branch": lambda n: (n[0], n[1], n[3], n[2]),
        "drop": lambda n: ("if", ("const", "i32", 0), [n], []),
    }
    for path, what in sites:
        changed = copy.copy(f)
        changed.body = replace(f.body, path, changes[what])
        yield f"{what} at {'.'.join(map(str, path))}", changed
