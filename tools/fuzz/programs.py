"""The test programs: made by Csmith or by shapes.py, then read as a syntax tree, so that main() and every change to a program
(announcing values, making it smaller) work the same on any of them."""
import copy
import pathlib
import random
import re
import subprocess

import common
import gaps
import library
import places
import shapes
import walks
from setup_tools import CSMITH, CLANG, HERE, STATE, pycparser

c_ast, c_parser, c_generator = pycparser.c_ast, pycparser.c_parser, pycparser.c_generator

INCLUDE = HERE / "include"
INTEGER = re.compile(r"u?int(8|16|32|64)_t$")

# The parser cannot read va_arg, so a variadic function is written with calls of macros that only the compiler sees.
VARIADIC = """typedef __builtin_va_list fz_va;
#define fz_start(a, l) __builtin_va_start(a, l)
#define fz_stop(a) __builtin_va_end(a)
#define fz_int(a) __builtin_va_arg(a, int)
#define fz_uint(a) __builtin_va_arg(a, unsigned)
#define fz_long(a) __builtin_va_arg(a, long)
#define fz_ulong(a) __builtin_va_arg(a, unsigned long)
#define fz_text(a) __builtin_va_arg(a, const char *)"""


def csmith_options(seed):
    """Small programs with many functions. What varies from seed to seed keeps the shapes from being all alike."""
    r = random.Random(seed)
    options = ["--nomain", "--no-volatiles", "--no-volatile-pointers", "--no-bitfields", "--no-float", "--no-packed-struct",
               "--max-funcs", r.randint(8, 18), "--max-block-size", r.randint(2, 4), "--max-block-depth", r.randint(2, 4),
               "--max-expr-complexity", r.randint(2, 6), "--max-array-dim", r.randint(1, 2),
               "--max-array-len-per-dim", r.randint(2, 9), "--max-pointer-depth", r.randint(1, 2),
               "--max-struct-fields", r.randint(2, 6), "--max-union-fields", r.randint(2, 4)]
    if r.random() < 0.5:
        options += ["--no-structs", "--no-unions"]
    elif r.random() < 0.6:
        options += ["--no-unions"]
    if r.random() < 0.85:      # by value they are rare in real code, and one fault with them hides all others
        options += ["--no-arg-structs", "--no-arg-unions", "--no-return-structs", "--no-return-unions"]
    for flag, share in (("--no-pointers", 0.15), ("--no-jumps", 0.3), ("--no-math64", 0.1), ("--no-consts", 0.3),
                        ("--no-safe-math", 0.0)):
        if r.random() < share:
            options.append(flag)
    return [str(o) for o in options]


def csmith(seed):
    """The preprocessed source of the program with this seed: one file that needs no header."""
    made = subprocess.run([str(CSMITH / "bin" / "csmith"), "--seed", str(seed), *csmith_options(seed)],
                          capture_output=True, text=True, timeout=60, check=True, cwd=STATE)  # it writes a file there
    text = re.sub(r"^static ", "", made.stdout, flags=re.M)
    return preprocess(text, next((CSMITH / "include").glob("csmith*")))


def preprocess(text, *includes):
    """One file that needs no header."""
    search = [x for folder in (INCLUDE, *includes) for x in ("-I", str(folder))]
    return subprocess.run([str(CLANG), "-E", "-P", "-nostdinc", *search, "-"], input=text, capture_output=True,
                          text=True, check=True).stdout


def parse(source):
    return c_parser.CParser().parse(source)


def prune(tree):
    """Drop the arithmetic helpers that are not used, among them all that need floating point."""
    bodies = {n.decl.name: n for n in tree.ext if isinstance(n, c_ast.FuncDef)}
    used, waiting = set(), [n for name, n in bodies.items() if not name.startswith("safe_")]
    while waiting:
        for name in set(re.findall(r"\bsafe_\w+", write(waiting.pop()))):
            if name in bodies and name not in used:
                used.add(name)
                waiting.append(bodies[name])
    tree.ext = [n for n in tree.ext if not (isinstance(n, c_ast.FuncDef) and n.decl.name.startswith("safe_")
                                            and n.decl.name not in used)]
    return tree


def write(tree):
    return c_generator.CGenerator().visit(tree)


def functions(tree):
    """{name: node} of the functions under test: all but the arithmetic helpers."""
    return {n.decl.name: n for n in tree.ext if isinstance(n, c_ast.FuncDef) and not n.decl.name.startswith("safe_")}


def is_variable(node):
    return isinstance(node, c_ast.Decl) and node.name is not None and not isinstance(node.type, c_ast.FuncDecl)


def variables(tree):
    return {n.name: n for n in tree.ext if is_variable(n)}


def integer(kind):
    """The name of the integer type of a declaration, or None."""
    if isinstance(kind, c_ast.TypeDecl) and isinstance(kind.type, c_ast.IdentifierType):
        name = " ".join(kind.type.names)
        return name if INTEGER.match(name) else None
    return None


def note(expression):
    wide = c_ast.Typename(None, [], None, c_ast.TypeDecl(None, [], None, c_ast.IdentifierType(["uint64_t"])))
    return c_ast.FuncCall(c_ast.ID("fz_note"), c_ast.ExprList([c_ast.Cast(wide, expression)]))


class Returns(c_ast.NodeVisitor):
    """Before each `return name;`, announce the value."""

    def generic_visit(self, node):
        for name, child in node.children():
            if isinstance(child, c_ast.Return) and isinstance(child.expr, c_ast.ID):
                both = c_ast.Compound([note(c_ast.ID(child.expr.name)), child])
                field, _, at = name.partition("[")
                if at:
                    getattr(node, field)[int(at[:-1])] = both
                else:
                    setattr(node, field, both)
            else:
                self.visit(child)


def announce(tree):
    """Let every function say what it was called with and what it gives back and holds at its end. A replacement
    has to make the same calls with the same values, so that much more of what it computes can be seen."""
    for function in functions(tree).values():
        body = function.body.block_items or []
        arguments = function.decl.type.args.params if function.decl.type.args else []
        entry = [note(c_ast.ID(p.name)) for p in arguments if isinstance(p, c_ast.Decl) and integer(p.type)]
        locals_ = [note(c_ast.ID(d.name)) for d in body if isinstance(d, c_ast.Decl) and integer(d.type)]
        if body and isinstance(body[-1], c_ast.Return):
            body = body[:-1] + locals_ + body[-1:]
        function.body.block_items = entry + body
        if integer(function.decl.type.type):
            Returns().visit(function.body)


EDGES = (0, 1, 2, 3, 5, 8, 16, 63, 100, 127, 128, 255, 256, 32767, 32768, 65535, 65536, 0x7fffffff, 0x80000000,
         0xffffffff, 0x100000000, 0x7fffffffffffffff, 0x8000000000000000)


def number(r):
    """A constant of 64 bits: near an edge of some width, or any."""
    v = r.choice(EDGES) + r.randint(-1, 1) if r.random() < 0.7 else r.getrandbits(r.choice((8, 32, 64)))
    return f"{(-v if r.random() < 0.3 else v) % 2 ** 64}UL"


def parameters(function):
    listed = function.decl.type.args.params if function.decl.type.args else []
    return [p for p in listed if isinstance(p, c_ast.Decl)]


def declared(kind, name):
    """The text that declares a variable of this type."""
    kind = copy.deepcopy(kind)
    inner = kind
    while not isinstance(inner, c_ast.TypeDecl):
        inner = inner.type
    inner.declname = name
    return write(c_ast.Decl(name, [], [], [], [], kind, None, None))


class Calls:
    """Calls of the functions from main(), with arguments of their own: most functions of a program never run, or run
    with one value. What a pointer points to is a variable made for this call."""

    def __init__(self, tree, r, length, at):
        """length: how many elements a pointer parameter gets; it points to the one at `at`."""
        self.walker, self.r, self.length, self.at = Walker(tree), r, length, at
        self.objects = []       # (name, type, initializer), in the order they must be declared
        self.calls = []         # (function, [argument, ...])

    def add(self, name, function):
        arguments = []
        for p in parameters(function):
            if isinstance(p.type, c_ast.PtrDecl):
                arguments.append(f"&{self.object(p.type.type, self.length)}[{self.at}]")
            elif integer(p.type):
                arguments.append(number(self.r))
            else:
                arguments.append(f"{self.object(p.type)}[1]")
        self.calls.append((name, arguments))

    def object(self, kind, count=3):
        values = [self.value(kind) for _ in range(count)]
        if " ".join(getattr(getattr(kind, "type", None), "names", [])) == "char":       # a text, which has to end
            values = [str(self.r.randint(32, 126)) for _ in range(count - 1)] + ["0"]
        name = f"fz_o{len(self.objects)}"
        length = c_ast.Constant("int", str(count))
        inner = copy.deepcopy(kind)
        self.objects.append((name, c_ast.ArrayDecl(inner, length, []), "{" + ", ".join(values) + "}"))
        return name

    def value(self, kind):
        if isinstance(kind, c_ast.PtrDecl):
            return f"&{self.object(kind.type)}[{self.r.randint(0, 2)}]"
        if isinstance(kind, c_ast.ArrayDecl):
            return "{" + ", ".join(self.value(kind.type) for _ in range(int(kind.dim.value.rstrip("uUlL"), 0))) + "}"
        if isinstance(kind, c_ast.TypeDecl):
            return self.value(kind.type)
        if isinstance(kind, (c_ast.Struct, c_ast.Union)):
            fields = kind.decls or self.walker.structs[kind.name].decls
            if isinstance(kind, c_ast.Union):
                fields = fields[:1]
            return "{" + ", ".join(self.value(f.type) for f in fields) + "}"
        name = " ".join(kind.names)
        if name in self.walker.typedefs and not INTEGER.match(name):
            return self.value(self.walker.typedefs[name])
        return number(self.r)


def aggregates_by_value(tree):
    """Whether a structure or union is passed or returned by value. x86-64 and ARM64 do that each in its own way, so C
    that is true to the one cannot be called by the other."""
    for node in functions(tree).values():
        for kind in [node.decl.type.type, *(p.type for p in parameters(node))]:
            if isinstance(kind, c_ast.TypeDecl) and isinstance(kind.type, (c_ast.Struct, c_ast.Union)):
                return True
    return False


def narrow_parameters(tree):
    """{function: {position: type}} of the parameters narrower than int."""
    found = {}
    for name, node in functions(tree).items():
        for i, p in enumerate(parameters(node)):
            kind = integer(p.type)
            if kind and INTEGER.match(kind)[1] in ("8", "16"):
                found.setdefault(name, {})[i] = kind
    return found


class CastArguments(c_ast.NodeVisitor):
    """Cut what is passed to a narrow parameter to its type, as the call did while the parameter had it."""

    def __init__(self, narrow):
        self.narrow = narrow

    def visit_FuncCall(self, node):
        self.generic_visit(node)
        for i, kind in self.narrow.get(getattr(node.name, "name", None), {}).items():
            to = c_ast.Typename(None, [], None, c_ast.TypeDecl(None, [], None, c_ast.IdentifierType([kind])))
            node.args.exprs[i] = c_ast.Cast(to, node.args.exprs[i])


def widened(tree):
    """The same program with every parameter narrower than int passed as int. It is how Clang calls on x86-64, and
    an answer may count on it; ARM64 promises nothing of the kind, so the programs there are built from this."""
    tree = copy.deepcopy(tree)
    CastArguments(narrow_parameters(tree)).visit(tree)
    for node in tree.ext:
        decl = node.decl if isinstance(node, c_ast.FuncDef) else node
        if not (isinstance(decl, c_ast.Decl) and isinstance(decl.type, c_ast.FuncDecl) and decl.type.args):
            continue
        narrowed = []
        for p in decl.type.args.params:
            kind = integer(p.type) if isinstance(p, c_ast.Decl) else None
            if kind and INTEGER.match(kind)[1] in ("8", "16") and p.name:
                wide = "uint32_t" if kind.startswith("u") else "int32_t"
                local = copy.deepcopy(p)
                local.init = c_ast.ID(f"{p.name}_w")
                p.name = p.type.declname = f"{p.name}_w"
                p.type.type = c_ast.IdentifierType([wide])
                narrowed.append(local)
        if isinstance(node, c_ast.FuncDef):
            node.body.block_items = narrowed + (node.body.block_items or [])
    return tree


class Program:
    """A syntax tree and the choices that are made once for a program."""

    def __init__(self, tree, weak, notes, objects=(), calls=(), origin=""):
        self.tree, self.weak, self.notes, self.origin = tree, weak, notes, origin
        self.objects, self.calls = list(objects), list(calls)

    @classmethod
    def generate(cls, seed, kind=None):
        """kind: csmith, shapes, walks, library, gaps, common or places; by default the odd seeds are shapes and the even seeds csmith."""
        kind = kind or ("shapes" if seed % 2 else "csmith")
        if kind == "csmith":
            tree = prune(parse(csmith(seed)))
        else:
            tree = parse(preprocess({"shapes": shapes, "walks": walks, "library": library, "gaps": gaps,
                                     "common": common, "places": places}[kind].source(seed)))
        r = random.Random(f"choices {seed}")
        # walks stay as small as they are written. gaps leave open in which order a C compiler makes calls, and how often
        # the library calls a comparison, so the order of what is announced means nothing there.
        notes = r.random() < 0.6 and kind not in ("walks", "gaps", "common", "places")
        # A weak function is neither put into its callers nor looked into by them.
        # What places asks is what a caller believes of a callee that it cannot look into.
        weak = sorted(name for name in functions(tree) if r.random() < 0.8 or kind == "places")
        if notes:
            announce(tree)
        length, at = {"shapes": (shapes.BUFFER, 0), "places": (places.BUFFER, places.AT)}.get(kind, (3, 1))
        driver = Calls(tree, r, length, at)
        for name, function in functions(tree).items():
            if name != "func_1" and not name.startswith("fzx_"):
                for _ in range(3):
                    driver.add(name, function)
        r.shuffle(driver.calls)
        return cls(tree, weak, notes, driver.objects, driver.calls, kind)

    def copy(self):
        return Program(copy.deepcopy(self.tree), list(self.weak), self.notes, self.objects, self.calls, self.origin)

    def source(self, wide=False):
        head = "".join(f"#pragma weak {name}\n" for name in self.weak if name in functions(self.tree))
        text = head + "void fz_note(unsigned long);\n" + write(widened(self.tree) if wide else self.tree)
        return text.replace("typedef int fz_va;", VARIADIC)

    def types(self):
        """The typedefs and the structures and unions, which main() needs too."""
        return [n for n in self.tree.ext if isinstance(n, c_ast.Typedef)
                or (isinstance(n, c_ast.Decl) and n.name is None)]

    def declaration(self, node):
        other = copy.copy(node)
        other.storage, other.init, other.funcspec = ["extern"], None, []
        return write(other) + ";"

    def stub(self):
        """The main() of the program that the engine is shown: it only starts the program."""
        entry = functions(self.tree)["func_1"]
        return "\n".join([write(c_ast.FileAST(self.types())), self.declaration(entry.decl),
                          "struct fz_object { const char *name; const char *at; unsigned long size; };",
                          "const struct fz_object fz_objects[] = {{0, 0, 0}};",
                          "int main(void) { func_1(); return 0; }", ""])

    def main(self, wide=False):
        """The main() of the programs that are run. It runs the program, then calls its functions with arguments of its
        own, and after each step writes the result and every variable."""
        have = functions(widened(self.tree) if wide else self.tree)
        globals_ = variables(self.tree)
        names = sorted(globals_)
        objects = {name: kind for name, kind, _ in self.objects}
        out = [write(c_ast.FileAST(self.types()))]
        out += [self.declaration(globals_[n]) for n in names]
        out += [self.declaration(have[n].decl) for n in sorted(have)]
        out.append("void fz_str(const char *); void fz_hex(unsigned long); void fz_ptr(const void *);")
        out.append("void fz_end(void); void fz_mark(unsigned long);")
        out.append("struct fz_object { const char *name; const char *at; unsigned long size; };")
        out += [f"{declared(kind, name)} = {init};" for name, kind, init in self.objects]
        out.append("const struct fz_object fz_objects[] = {")
        out += [f'    {{"{n}", (const char *)&{n}, sizeof {n}}},' for n in [*names, *objects]]
        out.append("    {0, 0, 0}};")
        walker = Walker(self.tree)
        out.append("static void fz_state(void) {")
        for n, kind in [*((n, globals_[n].type) for n in names), *objects.items()]:
            out.append(f'    fz_str("\\n{n}");')
            out += walker.dump(n, kind)
        out.append("}")
        out.append("int main(void) {")
        steps = [("func_1", [])] + [c for c in self.calls if c[0] in have]
        narrow = narrow_parameters(self.tree) if wide else {}
        for k, (name, arguments) in enumerate(steps):
            result = have[name].decl.type.type
            passed = [f"({narrow[name][i]}){a}" if i in narrow.get(name, {}) else a for i, a in enumerate(arguments)]
            call = f"{name}({', '.join(passed)})"
            out.append(f'    fz_mark({k}); fz_str("\\ncall {k} {name}");')
            if isinstance(result, c_ast.TypeDecl) and " ".join(getattr(result.type, "names", [])) == "void":
                out.append(f"    {call};")
            else:
                out += ["    {", f"    {declared(result, 'result')} = {call};", *walker.dump("result", result), "    }"]
            if k == 0 or k == len(steps) - 1 or k % 4 == 0:
                out.append("    fz_state();")
        out += ["    fz_end();", "    return 0;", "}", ""]
        return "\n".join(out)

    def steps(self):
        return [("func_1", [])] + [c for c in self.calls if c[0] in functions(self.tree)]


class Walker:
    """The statements that write a value of a type, part by part, so that padding is never looked at."""

    def __init__(self, tree):
        self.typedefs = {n.name: n.type for n in tree.ext if isinstance(n, c_ast.Typedef)}
        self.structs = {}
        for n in tree.ext:
            if isinstance(n, c_ast.Decl) and isinstance(n.type, (c_ast.Struct, c_ast.Union)) and n.type.decls:
                self.structs[n.type.name] = n.type
        self.depth = 0

    def dump(self, at, kind):
        if isinstance(kind, c_ast.PtrDecl):
            return [f"    fz_ptr((const void *){at});"]
        if isinstance(kind, c_ast.ArrayDecl):
            self.depth += 1
            i = f"i{self.depth}"
            inner = self.dump(f"{at}[{i}]", kind.type)
            self.depth -= 1
            return [f"    for (unsigned long {i} = 0; {i} < sizeof({at}) / sizeof(({at})[0]); {i}++) {{", *inner, "    }"]
        if isinstance(kind, c_ast.TypeDecl):
            return self.dump(at, kind.type)
        if isinstance(kind, c_ast.Struct):
            fields = kind.decls or self.structs[kind.name].decls
            return [line for f in fields for line in self.dump(f"{at}.{f.name}", f.type)]
        if isinstance(kind, c_ast.Union):
            return [f"    for (unsigned long u = 0; u < sizeof({at}); u++) fz_hex(((const unsigned char *)&{at})[u]);"]
        name = " ".join(kind.names)
        if name in self.typedefs and not INTEGER.match(name):
            return self.dump(at, self.typedefs[name])
        return [f"    fz_hex((unsigned long){at});"]
