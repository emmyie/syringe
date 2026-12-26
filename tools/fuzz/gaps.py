"""Programs with what the other generators leave out: structures of two whole numbers by value, pointers to functions
in tables and in structures, volatile, bit-fields, memory from the heap, numbers of 8 and 16 bits, and pointers just
in front of and behind an array. A program has one of these kinds, its seed says which, so that what fails can be counted
by kind.

Every program has a defined meaning (a pointer just in front of an array is made from the address as an integer): indices are reduced to their arrays, loops and recursion are bounded, and what
main() cannot call with arguments at random is named fzx_."""
import random

KINDS = ["structs", "pointers", "volatile", "bits", "heap", "narrow", "edges"]
NARROW = ["int8_t", "uint8_t", "int16_t", "uint16_t"]
WHOLE = ["int8_t", "uint8_t", "int16_t", "uint16_t", "int32_t", "uint32_t", "int64_t", "uint64_t"]


class Gaps:
    def __init__(self, seed):
        self.r = random.Random(f"gaps {seed}")
        self.kind = KINDS[seed % len(KINDS)]
        self.head, self.out, self.helpers, self.tables = ["#include <stdint.h>"], [], [], []
        self.made = 0

    def name(self, stem):
        self.made += 1
        return f"{stem}{self.made}"

    def values(self, n):
        return ", ".join(str(self.r.randint(1, 120)) for _ in range(n))

    # ---- structures by value

    def structs_data(self):
        r = self.r
        self.pairs = []
        shapes = [("uint64_t", "uint64_t"), ("uint32_t", "uint32_t"), ("uint64_t", "uint32_t"), ("int8_t", "int64_t"),
                  ("int32_t", "int32_t"), ("uint16_t", "uint64_t"), ("int64_t", "int64_t"), ("uint32_t", "uint8_t")]
        for x, y in r.sample(shapes, r.randint(1, 3)):
            tag = self.name("P")
            self.head.append(f"struct {tag} {{ {x} x; {y} y; }};")
            table = f"g_{tag.lower()}"
            rows = ", ".join("{%d, %d}" % (r.randint(1, 120), r.randint(1, 120)) for _ in range(4))
            self.out.append(f"struct {tag} {table}[4] = {{{rows}}};")
            make, take, mix = self.name("fz_make"), self.name("fz_take"), self.name("fz_mix")
            self.helpers.append(f"struct {tag} {make}(uint64_t a, uint64_t b)\n{{\n    struct {tag} s;\n"
                                f"    s.x = ({x})(a + {r.randint(0, 9)});\n    s.y = ({y})(b * {r.choice([1, 3, 31])});\n"
                                f"    return s;\n}}")
            # So many numbers in front that the structure finds one register left, or none.
            before = r.choice([0, 1, 4, 5, 6, 7])
            listed = "".join(f"uint64_t a{i}, " for i in range(before))
            added = "".join(f" + a{i} * {i + 2}" for i in range(before))
            after = r.random() < 0.5
            self.helpers.append(f"uint64_t {take}({listed}struct {tag} s{', uint32_t last' if after else ''})\n{{\n"
                                f"    return (uint64_t)s.x * 31 + (uint64_t)s.y{added}{' + last * 7u' if after else ''};\n}}")
            op = r.choice(["swap", "add", "pick", "change"])
            if op == "swap":
                body = f"    struct {tag} s;\n    s.x = ({x})b.y;\n    s.y = ({y})a.x;\n    return s;"
            elif op == "add":
                body = f"    a.x = ({x})((uint64_t)a.x + (uint64_t)b.x);\n    a.y = ({y})((uint64_t)a.y ^ (uint64_t)b.y);\n    return a;"
            elif op == "pick":
                body = "    if ((uint64_t)a.x < (uint64_t)b.x) return b;\n    return a;"
            else:
                body = f"    {table}[k % 4] = a;\n    a.y = ({y})(a.y + 1);\n    if (k & 1) return {table}[(k + 1) % 4];\n    return a;"
            self.helpers.append(f"struct {tag} {mix}(struct {tag} a, struct {tag} b, uint32_t k)\n{{\n{body}\n}}")
            self.pairs.append((tag, table, make, take, mix, before, after, x, y))

    def structs(self):
        r = self.r
        tag, table, make, take, mix, before, after, x, y = r.choice(self.pairs)
        args = "".join(f"sum + {i}, " for i in range(before))
        last = ", p + 3" if after else ""
        s, t = self.name("s"), self.name("t")
        lines = [f"struct {tag} {s} = {make}(p, sum + {r.randint(1, 99)});",
                 f"sum = sum * 31 + {take}({args}{s}{last});"]
        for _ in range(r.randint(1, 3)):
            kind = r.choice(["mix", "store", "field", "loop", "chain"])
            if kind == "mix":
                lines.append(f"{s} = {mix}({s}, {table}[p % 4], p);\n    sum = sum * 31 + (uint64_t){s}.x + 3 * (uint64_t){s}.y;")
            elif kind == "store":
                lines.append(f"{table}[sum % 4] = {s};\n    sum += (uint64_t){table}[p % 4].y;")
            elif kind == "field":
                lines.append(f"sum = sum * 31 + (uint64_t){make}(sum, p).{r.choice('xy')};")
            elif kind == "loop":
                lines.append(f"for (int i = 0; i < 4; i++) {{ {s} = {mix}({table}[i], {s}, i); "
                             f"sum = sum * 31 + {take}({args}{s}{last}); }}")
            else:
                lines.append(f"struct {tag} {t} = {mix}({make}(p, 1), {make}(sum, p), p);\n"
                             f"    sum = sum * 31 + {take}({args}{t}{last}) + (uint64_t){t}.x;")
                t = self.name("t")
        return lines

    # ---- pointers to functions

    def pointers_data(self):
        r = self.r
        self.head.append("typedef uint64_t (*fz_bin)(uint64_t, uint64_t);")
        self.head.append("typedef void (*fz_each)(void *, uint32_t);")
        self.head.append("void qsort(void *, unsigned long, unsigned long, int (*)(const void *, const void *));")
        self.head.append("void *bsearch(const void *, const void *, unsigned long, unsigned long, "
                         "int (*)(const void *, const void *));")
        self.ops = []
        for _ in range(r.randint(3, 5)):
            f = self.name("fz_op")
            body = r.choice(["a + b", "a - b", "a * 31 + b", "a ^ (b >> 3)", "a < b ? a : b", "b ? a % b : a",
                             "(a << (b & 7)) | 1", "a * a + b"])
            self.helpers.append(f"uint64_t {f}(uint64_t a, uint64_t b)\n{{\n    return {body};\n}}")
            self.ops.append(f)
        self.head.append("struct V { const char *name; fz_bin run; fz_bin undo; uint32_t arg; };")
        self.rows = r.randint(2, 5)
        for n in range(2):
            rows = ", ".join('{"%s", %s, %s, %d}' % (r.choice(["add", "sub", "x", ""]), r.choice(self.ops),
                                                     r.choice(self.ops), r.randint(1, 99)) for _ in range(self.rows))
            self.tables.append(f"{'const ' if n else ''}struct V g_v{n}[{self.rows}] = {{{rows}}};")
        self.tables.append(f"fz_bin g_bins[4] = {{{', '.join(r.choice(self.ops) for _ in range(4))}}};")
        self.tables.append(f"const struct V *g_at = g_v{r.randrange(2)};")
        self.out.append(f"uint32_t g_w[8] = {{{self.values(8)}}};")
        self.out.append(f"int32_t g_n[8] = {{{self.values(8)}}};")

    def pointers(self):
        r = self.r
        rows = self.rows
        lines = []
        for _ in range(r.randint(2, 4)):
            kind = r.choice(["run", "walk", "pointer", "apply", "context", "sort", "search", "switch", "local"])
            table = f"g_v{r.randrange(2)}"
            if kind == "run":
                lines.append(f"sum = {table}[p % {rows}].run(sum, {table}[p % {rows}].arg);")
            elif kind == "walk":
                lines.append(f"for (int i = 0; i < {rows}; i++) sum = sum * 3 + {table}[i].{r.choice(['run', 'undo'])}(sum, "
                             f"{table}[i].arg + (uint64_t){table}[i].name[0]);")
            elif kind == "pointer":
                lines.append(f"g_at = &{table}[p % {rows}];\n    sum += g_at->run(sum, g_at->arg);\n"
                             f"    if (g_at->undo != {r.choice(self.ops)}) sum = g_at->undo(sum, p);")
            elif kind == "apply":
                f = self.name("fzx_apply")
                self.helpers.append(f"uint64_t {f}(const struct V *v, fz_bin then, uint64_t x)\n{{\n"
                                    f"    x = v->run(x, v->arg);\n    if (then) x = then(x, v->arg);\n    return x;\n}}")
                lines.append(f"sum = {f}(&{table}[p % {rows}], p & 1 ? {r.choice(self.ops)} : g_bins[sum % 4], sum);")
                if r.random() < 0.5:
                    lines.append(f"sum = {f}(g_at, 0, sum + 1);")
            elif kind == "context":
                tag, f, each = self.name("C"), self.name("fzx_cb"), self.name("fzx_each")
                self.head.append(f"struct {tag} {{ uint64_t total; uint32_t count; uint32_t skip; }};")
                self.helpers.append(f"void {f}(void *context, uint32_t x)\n{{\n    struct {tag} *c = context;\n"
                                    f"    if (x % 3 == c->skip) return;\n    c->total = c->total * 31 + x;\n    c->count++;\n}}")
                self.helpers.append(f"void {each}(const uint32_t *a, int n, fz_each call, void *context)\n{{\n"
                                    f"    for (int i = 0; i < n; i++) call(context, a[i]);\n}}")
                c = self.name("c")
                lines.append(f"struct {tag} {c} = {{0, 0, p % 3}};\n    {each}(g_w, 1 + p % 8, {f}, &{c});\n"
                             f"    sum += {c}.total + {c}.count;")
            elif kind == "sort":
                f = self.name("fzx_order")
                back = r.random() < 0.5
                self.helpers.append(f"int {f}(const void *x, const void *y)\n{{\n    int32_t a = *(const int32_t *)x;\n"
                                    f"    int32_t b = *(const int32_t *)y;\n"
                                    f"    return {'(b > a) - (b < a)' if back else '(a > b) - (a < b)'};\n}}")
                lines.append(f"g_n[p % 8] = (int32_t)(sum % 200);\n    qsort(g_n, 8, sizeof(g_n[0]), {f});\n"
                             f"    for (int i = 0; i < 8; i++) sum = sum * 31 + (uint64_t)g_n[i];")
            elif kind == "search":
                f = self.name("fzx_order")
                self.helpers.append(f"int {f}(const void *x, const void *y)\n{{\n    uint32_t a = *(const uint32_t *)x;\n"
                                    f"    uint32_t b = *(const uint32_t *)y;\n    return (a > b) - (a < b);\n}}")
                self.out.append(f"const uint32_t g_k{self.made}[6] = {{2, 3, 5, 8, 13, 21}};")
                a, key = f"g_k{self.made}", self.name("key")
                lines.append(f"uint32_t {key} = p % 24;\n    const uint32_t *{key}_at = bsearch(&{key}, {a}, 6, sizeof({a}[0]), {f});\n"
                             f"    sum = sum * 31 + ({key}_at ? (uint64_t)({key}_at - {a}) : 9);")
            elif kind == "switch":
                lines.append(f"switch (p % 4) {{ case 0: g_bins[0] = g_bins[1]; break; case 1: g_bins[p % 3] = "
                             f"{r.choice(self.ops)}; break; default: sum += g_bins[p % 4](p, sum); }}\n"
                             f"    sum = g_bins[sum % 4](sum, p);")
            else:
                f = self.name("run")
                lines.append(f"fz_bin {f}[3] = {{{', '.join(r.choice(self.ops) for _ in range(3))}}};\n"
                             f"    {f}[p % 3] = g_bins[p % 4];\n    for (int i = 0; i < 3; i++) sum = {f}[i](sum, i + p);")
        return lines

    # ---- volatile

    def volatile_data(self):
        r = self.r
        self.cells = []
        for n in range(r.randint(3, 6)):
            t = r.choice(WHOLE)
            length = r.choice([0, 0, 2, 4, 8])
            if length:
                self.out.append(f"volatile {t} g_v{n}[{length}] = {{{self.values(length)}}};")
            else:
                self.out.append(f"volatile {t} g_v{n} = {r.randint(1, 120)};")
            self.cells.append((f"g_v{n}", t, length))
        self.out.append(f"uint32_t g_plain[4] = {{{self.values(4)}}};")

    def volatile(self):
        r = self.r
        lines = []
        for _ in range(r.randint(2, 5)):
            name, t, length = r.choice(self.cells)
            x = f"{name}[p % {length}]" if length else name
            kind = r.choice(["twice", "update", "local", "through", "poll", "struct", "both", "order"])
            v = self.name("v")
            if kind == "twice":
                lines.append(f"sum = sum * 31 + (uint64_t){x};\n    sum = sum * 31 + (uint64_t){x};")
            elif kind == "update":
                op = r.choice(["|", "&", "+", "^"])         # as unsigned, so that nothing overflows
                lines.append(f"{x} = ({t})((uint64_t){x} {op} (p + {r.randint(1, 9)}));\n    "
                             f"{x} = ({t})((uint64_t){x} + 1);\n    sum += (uint64_t){x};")
            elif kind == "local":
                lines.append(f"volatile {t} {v} = ({t})sum;\n    {v} = ({t})((uint64_t){v} + (uint64_t){x});\n    sum = sum * 31 + (uint64_t){v};")
            elif kind == "through":
                lines.append(f"volatile {t} *{v} = &{x};\n    *{v} = ({t})((uint64_t)*{v} * 3 + p);\n    sum += (uint64_t)*{v} + (uint64_t){x};")
            elif kind == "poll":
                lines.append(f"for (int i = 0; i < 100 && (uint32_t){x} % 7 != 3; i++) {x} = ({t})((uint64_t){x} + 1);\n    sum += (uint64_t){x};")
            elif kind == "struct":
                tag = self.name("H")
                self.head.append(f"struct {tag} {{ volatile uint32_t status; uint32_t data; volatile uint16_t control; }};")
                self.out.append(f"struct {tag} g_{tag.lower()};")
                s = f"g_{tag.lower()}"
                lines.append(f"{s}.control = (uint16_t)p;\n    {s}.status |= {s}.control & 5;\n    {s}.data += {s}.status;\n"
                             f"    sum += {s}.data + {s}.status;")
            elif kind == "both":
                lines.append(f"g_plain[p % 4] = (uint32_t){x};\n    {x} = ({t})g_plain[(p + 1) % 4];\n"
                             f"    sum += g_plain[p % 4] + (uint64_t){x};")
            else:
                other, u, size = r.choice(self.cells)
                y = f"{other}[sum % {size}]" if size else other
                lines.append(f"{x} = ({t})p;\n    {y} = ({u}){x};\n    {x} = ({t}){y};\n    sum += (uint64_t){x} + (uint64_t){y};")
        return lines

    # ---- bit-fields

    def bits_data(self):
        r = self.r
        self.records = []
        for _ in range(r.randint(1, 3)):
            tag = self.name("B")
            fields = []
            for k in range(r.randint(3, 7)):
                base = r.choice(["uint32_t", "uint32_t", "int32_t", "uint64_t", "int64_t", "uint8_t", "int16_t", "uint16_t"])
                most = int(base.split("int")[1].split("_")[0])
                width = r.choice([1, 2, 3, 5, 7, 8, 11, 13, 16, 24, 31, 33, 40])
                if r.random() < 0.8:
                    fields.append((f"f{k}", base, min(width, most - (most > 32) * 0)))
                else:
                    fields.append((f"f{k}", base, 0))
            listed = " ".join(f"{t} {n}{f' : {w}' if w else ''};" for n, t, w in fields)
            self.head.append(f"struct {tag} {{ {listed} }};")
            table = f"g_{tag.lower()}"
            rows = ", ".join("{%s}" % ", ".join("1" if w == 1 else str(r.randint(0, 1)) for _, _, w in fields)
                             for _ in range(3))
            self.out.append(f"struct {tag} {table}[3]" + (f" = {{{rows}}}" if r.random() < 0.7 else "") + ";")
            self.records.append((tag, table, fields))

    def bits(self):
        r = self.r
        lines = []
        for _ in range(r.randint(3, 6)):
            tag, table, fields = r.choice(self.records)
            (f, t, w), (g, u, _) = r.choice(fields), r.choice(fields)
            a, b = f"{table}[p % 3]", f"{table}[sum % 3]"
            kind = r.choice(["set", "add", "read", "test", "copy", "between", "count", "local", "pointer"])
            if kind == "set":
                lines.append(f"{a}.{f} = ({t})(p * {r.choice([1, 37, 1000003])} + {r.randint(0, 99)});\n    sum = sum * 31 + (uint64_t){a}.{f};")
            elif kind == "add":
                lines.append(f"{a}.{f} = ({t})((uint64_t){a}.{f} + {r.randint(1, 9)});\n    sum = sum * 31 + (uint64_t){a}.{f};")
            elif kind == "read":
                lines.append(f"sum = sum * 31 + (uint64_t){a}.{f} + 3 * (uint64_t){b}.{g};")
            elif kind == "test":
                lines.append(f"if ({a}.{f} < {r.choice(['0', '1', '3', '-1', '(int)p'])}) sum += {r.randint(1, 99)};\n"
                             f"    if ({b}.{g}) sum ^= 0x5555;")
            elif kind == "copy":
                lines.append(f"{b} = {a};\n    sum += (uint64_t){table}[0].{f};")
            elif kind == "between":
                lines.append(f"{a}.{f} = ({t}){b}.{g};\n    sum += (uint64_t){a}.{f};")
            elif kind == "count":
                lines.append(f"for (int i = 0; i < 9 && {a}.{f} != 3; i++) {{ {a}.{f} = ({t})((uint64_t){a}.{f} + 1); sum++; }}")
            elif kind == "local":
                v = self.name("v")
                lines.append(f"struct {tag} {v} = {a};\n    {v}.{f} = ({t}){v}.{g};\n    {v}.{g} = ({u})((uint64_t){v}.{g} + 1);\n"
                             f"    sum = sum * 31 + (uint64_t){v}.{f} + (uint64_t){v}.{g};\n    {b} = {v};")
            else:
                v = self.name("v")
                lines.append(f"struct {tag} *{v} = &{a};\n    {v}->{f} ^= ({t})sum;\n    sum = sum * 31 + (uint64_t){v}->{f};")
        return lines

    # ---- the heap

    def heap_data(self):
        self.head += ["void *malloc(unsigned long);", "void *calloc(unsigned long, unsigned long);",
                      "void *realloc(void *, unsigned long);", "void free(void *);",
                      "void *memcpy(void *, const void *, unsigned long);", "void *memset(void *, int, unsigned long);",
                      "struct node { struct node *next; uint32_t value; };",
                      "struct tree { struct tree *left; struct tree *right; int32_t key; uint32_t count; };",
                      "struct vector { uint32_t *data; unsigned long length; unsigned long capacity; };"]
        self.out.append(f"uint32_t g_w[8] = {{{self.values(8)}}};")
        self.out += ["struct node *g_list;", "struct vector g_vec;"]
        self.helpers.append("void fzx_push(struct vector *v, uint32_t x)\n{\n    if (v->length == v->capacity) {\n"
                            "        v->capacity = v->capacity * 2 + 1;\n"
                            "        v->data = realloc(v->data, v->capacity * sizeof(uint32_t));\n    }\n"
                            "    v->data[v->length++] = x;\n}")
        self.helpers.append("struct tree *fzx_insert(struct tree *root, int32_t key)\n{\n    if (!root) {\n"
                            "        root = calloc(1, sizeof(struct tree));\n        root->key = key;\n    }\n"
                            "    if (key < root->key) root->left = fzx_insert(root->left, key);\n"
                            "    else if (key > root->key) root->right = fzx_insert(root->right, key);\n"
                            "    else root->count++;\n    return root;\n}")
        self.helpers.append("uint64_t fzx_total(struct tree *root)\n{\n    if (!root) return 1;\n"
                            "    uint64_t x = fzx_total(root->left) * 31 + (uint64_t)root->key + root->count;\n"
                            "    x = x * 7 + fzx_total(root->right);\n    free(root);\n    return x;\n}")

    def heap(self):
        r = self.r
        lines = []
        for _ in range(r.randint(2, 4)):
            kind = r.choice(["array", "list", "global list", "vector", "tree", "copy", "rows"])
            v = self.name("v")
            if kind == "array":
                t = r.choice(WHOLE)
                lines.append(f"unsigned long {v}_n = 1 + p % 9;\n    {t} *{v} = malloc({v}_n * sizeof({t}));\n"
                             f"    for (unsigned long i = 0; i < {v}_n; i++) {v}[i] = ({t})(g_w[i % 8] + i);\n"
                             f"    for (unsigned long i = {v}_n; i != 0; i--) sum = sum * 31 + (uint64_t){v}[i - 1];\n"
                             f"    free({v});")
            elif kind == "list":
                lines.append(f"struct node *{v} = 0;\n    for (uint32_t i = 0; i < 1 + p % 7; i++) {{\n"
                             f"        struct node *n = malloc(sizeof *n);\n        n->value = g_w[i] + i;\n"
                             f"        n->next = {v};\n        {v} = n;\n    }}\n    while ({v}) {{\n"
                             f"        struct node *n = {v}->next;\n        sum = sum * 31 + {v}->value;\n"
                             f"        free({v});\n        {v} = n;\n    }}")
            elif kind == "global list":
                lines.append(f"struct node *{v} = calloc(1, sizeof(struct node));\n    {v}->value = p + {r.randint(1, 9)};\n"
                             f"    {v}->next = g_list;\n    g_list = {v};\n"
                             f"    for ({v} = g_list; {v}; {v} = {v}->next) sum = sum * 31 + {v}->value;\n"
                             f"    if (g_list->next && g_list->next->next) {{ {v} = g_list->next; g_list->next = {v}->next; free({v}); }}")
            elif kind == "vector":
                which = r.choice(["g_vec", "local"])
                if which == "local":
                    lines.append(f"struct vector {v} = {{0, 0, 0}};\n    for (uint32_t i = 0; i < p % 11; i++) fzx_push(&{v}, i * p);\n"
                                 f"    for (unsigned long i = 0; i < {v}.length; i++) sum = sum * 31 + {v}.data[i];\n    free({v}.data);")
                else:
                    lines.append(f"for (uint32_t i = 0; i < p % 5; i++) fzx_push(&g_vec, (uint32_t)sum + i);\n"
                                 f"    sum += g_vec.length ? g_vec.data[p % g_vec.length] + g_vec.data[g_vec.length - 1] : 7;")
            elif kind == "tree":
                lines.append(f"struct tree *{v} = 0;\n    for (int i = 0; i < 8; i++) {v} = fzx_insert({v}, (int32_t)(g_w[i] ^ p) % 16);\n"
                             f"    sum += fzx_total({v});")
            elif kind == "copy":
                lines.append(f"uint32_t *{v} = malloc(sizeof g_w);\n    memcpy({v}, g_w, sizeof g_w);\n"
                             f"    {v}[p % 8] += p;\n    g_w[(p + 1) % 8] = {v}[p % 8];\n    memset({v} + p % 4, 0, (p % 5) * 4);\n"
                             f"    for (int i = 0; i < 8; i++) sum = sum * 31 + {v}[i];\n    free({v});")
            else:
                lines.append(f"uint16_t **{v} = malloc(3 * sizeof *{v});\n    for (int i = 0; i < 3; i++) {{\n"
                             f"        {v}[i] = calloc(4, sizeof **{v});\n        {v}[i][(p + i) % 4] = (uint16_t)(p + i + 1);\n    }}\n"
                             f"    for (int i = 0; i < 3; i++) for (int j = 0; j < 4; j++) sum = sum * 31 + {v}[i][j];\n"
                             f"    for (int i = 0; i < 3; i++) free({v}[i]);\n    free({v});")
        return lines

    # ---- numbers of 8 and 16 bits

    def edge(self, t):
        bits = 8 if t.endswith("int8_t") else 16
        top = 1 << bits
        return self.r.choice([0, 1, 2, top // 2 - 1, top // 2, top // 2 + 1, top - 7, top - 1, top // 3,
                              self.r.randrange(top), self.r.randrange(top)])

    def narrow_data(self):
        r = self.r
        self.getters, self.cells = [], []
        for n in range(r.randint(3, 6)):
            t = r.choice(NARROW)
            if r.random() < 0.5:
                length = r.choice([2, 4, 8])
                self.out.append(f"{t} g_a{n}[{length}] = {{{', '.join(f'({t}){self.edge(t)}u' for _ in range(length))}}};")
                self.cells.append((f"g_a{n}", t, length))
            else:
                self.out.append(f"{t} g_s{n} = ({t}){self.edge(t)}u;")
                self.cells.append((f"g_s{n}", t, 0))
        for _ in range(r.randint(5, 9)):
            t, u = r.choice(NARROW), r.choice(NARROW)
            f, kind = self.name("fz_get"), r.choice(["constant", "either", "sum", "load", "cut", "switch", "test", "through"])
            if kind == "constant":
                args, body = [], f"return ({t}){self.edge(t)}u;"
            elif kind == "either":
                args, body = ["uint32_t"], f"return a0 & 1 ? ({t}){self.edge(t)}u : ({t}){self.edge(t)}u;"
            elif kind == "sum":
                how = r.choice(["a0 + a1", "a0 - a1", "a0 ^ a1", "(uint32_t)a0 * (uint32_t)a1", "a0 | a1",
                                "a0 > a1 ? a0 : a1", f"a0 + {self.edge(t)}", "(uint32_t)a0 << (a1 & 7)", "a0 >> (a1 & 7)",
                                "a0 / 7 + a1 % 5", "-a0", "~a0", "a0 < a1"])
                args, body = [t, u], f"return ({t})({how});"
            elif kind == "load":
                name, _, length = r.choice(self.cells)
                args, body = ["uint32_t"], f"return ({t}){name}{f'[a0 % {length}]' if length else ''};"
            elif kind == "cut":
                args, body = ["uint64_t"], f"return ({t})(a0 * {r.choice([1, 31, 1000003])}u + {r.randint(0, 999)}u);"
            elif kind == "switch":
                cases = " ".join(f"case {k}: return ({t}){self.edge(t)}u;" for k in range(r.randint(2, 6)))
                args, body = ["uint32_t"], f"switch (a0 % 8) {{ {cases} }}\n    return ({t}){self.edge(t)}u;"
            elif kind == "test":
                args, body = [t, u], (f"if (a0 == ({t}){self.edge(t)}u) return ({t}){self.edge(t)}u;\n"
                                      f"    if (a1 < ({u}){self.edge(u)}u) return ({t})a1;\n    return a0;")
            else:
                args, body = [t], f"return a0;"
            params = ", ".join(f"{x} a{i}" for i, x in enumerate(args)) or "void"
            self.helpers.append(f"{t} {f}({params})\n{{\n    {body}\n}}")
            self.getters.append((f, t, args))
        for _ in range(r.randint(1, 3)):
            args = [r.choice(NARROW) for _ in range(r.choice([2, 3, 4, 7, 8, 9]))]
            f = self.name("fz_take")
            parts = " + ".join(r.choice([f"(uint64_t)a{i} * {i + 2}", f"(uint64_t)(a{i} < {self.edge(x)})",
                                         f"(uint64_t)(int64_t)a{i}", f"(uint64_t)(a{i} == ({x}){self.edge(x)}u) * 9",
                                         f"(uint64_t)((int)a{i} / 3)"]) for i, x in enumerate(args))
            self.helpers.append(f"uint64_t {f}({', '.join(f'{x} a{i}' for i, x in enumerate(args))})\n{{\n"
                                f"    return {parts};\n}}")
            self.getters.append((f, "uint64_t", args))

    def value(self, t, depth=1):
        r = self.r
        fitting = [g for g in self.getters if g[1] in NARROW]
        kind = r.choice(["constant", "call", "call", "cell", "sum"] if depth else ["constant", "cell"])
        if kind == "constant":
            return f"({t}){self.edge(t)}u"
        if kind == "cell":
            name, _, length = r.choice(self.cells)
            return f"({t}){name}{f'[sum % {length}]' if length else ''}"
        if kind == "sum":
            return f"({t})({self.value(t, 0)} + (p >> {r.randint(0, 9)}))"
        f, _, args = r.choice(fitting)
        passed = ", ".join(self.value(x, depth - 1) if x in NARROW else r.choice(["p", "(uint32_t)sum"]) for x in args)
        return f"({t}){f}({passed})"

    def narrow(self):
        r = self.r
        lines = []
        for _ in range(r.randint(3, 6)):
            kind = r.choice(["keep", "compare", "pass", "store", "return", "count", "take"])
            f, t, args = r.choice([g for g in self.getters if g[1] in NARROW])
            passed = ", ".join(self.value(x) if x in NARROW else r.choice(["p", "(uint32_t)sum"]) for x in args)
            v = self.name("v")
            if kind == "keep":
                u = r.choice(NARROW + [t, t])
                lines.append(f"{u} {v} = {f}({passed});\n    sum = sum * 31 + (uint64_t){v};")
            elif kind == "compare":
                op = r.choice(["==", "!=", "<", ">", "<=", ">="])
                other = r.choice([str(self.edge(t)), f"(-{r.randint(1, 9)})", f"({t}){self.edge(t)}u", "(int)p"])
                lines.append(f"if ({f}({passed}) {op} {other}) sum += {r.randint(1, 99)};\n    else sum = sum * 3;")
            elif kind == "pass":
                g, _, more = r.choice(self.getters)
                inner = ", ".join(f"{f}({passed})" if i == 0 and x in NARROW else
                                  self.value(x, 0) if x in NARROW else "(uint32_t)sum" for i, x in enumerate(more))
                lines.append(f"sum = sum * 31 + (uint64_t){g}({inner});")
            elif kind == "store":
                name, u, length = r.choice(self.cells)
                x = f"{name}[p % {length}]" if length else name
                lines.append(f"{x} = ({u}){f}({passed});\n    sum = sum * 31 + (uint64_t){x};")
            elif kind == "return":
                lines.append(f"sum = sum * 31 + (uint64_t){f}({passed});")
            elif kind == "count":
                lines.append(f"for ({t} {v} = {f}({passed}), i = 0; i < 5; i++) {{ {v}{r.choice(['++', '--'])}; "
                             f"sum = sum * 7 + (uint64_t){v}; }}")
            else:
                g, _, more = r.choice([g for g in self.getters if g[1] == "uint64_t"])
                lines.append(f"sum = sum * 31 + {g}({', '.join(self.value(x) for x in more)});")
        return lines

    # ---- just in front of and behind an array, with a write between two reads

    def edges_data(self):
        r = self.r
        common = r.choice(WHOLE)
        for n in range(r.randint(3, 5)):
            t = common if r.random() < 0.6 else r.choice(WHOLE)
            length = r.choice([1, 2, 3, 4, 4, 8])
            start = f" = {{{self.values(length)}}}" if r.random() < 0.75 else ""
            self.out.append(f"{t} g_a{n}[{length}]{start};")
            self.records = getattr(self, "records", []) + [(f"g_a{n}", t, length)]
        self.helpers.append("void fz_look(long *x)\n{\n    (void)x;\n}")

    def edges(self):
        r = self.r
        a, t, n = r.choice(self.records)
        b, u, m = r.choice(self.records)
        low = r.choice([0, 0, r.randrange(n)])
        kind = r.choice(["before", "before index", "end variable", "end global", "behind", "down past", "begin variable",
                         "both ends"])
        target, value = r.choice([(f"{b}[{r.randrange(m)}] =", f"({u})(sum + 1)"),
                                  (f"{a}[{r.randrange(n)}] =", f"({t})(sum + 1)"),
                                  (f"{b}[sum % {m}] =", f"({u})sum"), (f"{a}[sum % {n}] +=", "1")])
        write = f"{target} {value};"
        # A walk from a - 1 has no defined meaning, and GCC and Clang do keep what they read before a write that they
        # can see. Behind a pointer that they cannot see through, they have to read again.
        if kind in ("before", "before index", "both ends"):
            put = self.name("fz_put")
            self.out.append(f"void {put}(uint64_t sum)\n{{\n    {write}\n}}\nvoid (*volatile {put}_call)(uint64_t) = {put};")
            write = f"{put}_call(sum);"

        def twice(x):
            return f"sum = sum * 31 + (uint64_t){x}; {write} sum = sum * 31 + (uint64_t){x};"
        v = self.name("q")
        # as integers: the same code as a - 1, which C forbids and much real code does
        before = f"({t} *)((unsigned long){a} - sizeof({t}))"
        if kind == "before":
            lines = [f"{t} *{v} = {before};", f"{t} *{v}_end = {a} + {n} - 1;",
                     f"while ({v} {r.choice(['<', '!='])} {v}_end) {{ ++{v}; {twice('*' + v)} }}"]
        elif kind == "before index":
            lines = [f"{t} *{v} = {before};", f"for (long i = {low + 1}; i <= {n}; i++) {{ {twice(f'{v}[i]')} }}"]
        elif kind == "end variable":
            lines = [f"{t} *{v}_end = {a} + {n};", f"for ({t} *{v} = {a} + {low}; {v} != {v}_end; {v}++) {{ {twice('*' + v)} }}"]
        elif kind == "end global":
            self.out.append(f"{t} *g_{v};")
            lines = [f"g_{v} = {a} + {n};",
                     f"for ({t} *{v} = {a} + {low}; {v} < g_{v}; {v}++) {{ {twice('*' + v)} }}\n    g_{v} = {a};"]
        elif kind == "behind":
            k = r.randint(1, n)
            lines = [f"{t} *{v} = {a} + {n};", f"{twice(f'{v}[-{k}]')}",
                     f"{v}[-1] = ({t})p; sum += (uint64_t){v}[-{k}];"]
        elif kind == "down past":
            lines = [f"{t} *{v} = {a} + {n} - 1;", f"{t} *{v}_stop = {a} + {low};",
                     f"do {{ {twice('*' + v)} }} while ({v}-- != {v}_stop);"]
        elif kind == "begin variable":
            lines = [f"{t} *{v}_stop = {a} + {low};", f"{t} *{v} = {a} + {n};",
                     f"while ({v} {r.choice(['>', '!='])} {v}_stop) {{ --{v}; {twice('*' + v)} }}"]
        else:
            lines = [f"{t} *{v} = {before};", f"{t} *{v}_end = {a} + {n};",
                     f"while (++{v} < {v}_end) {{ {twice('*' + v)} sum += (uint64_t){v}_end[-1]; }}"]
        if r.random() < 0.5:        # another local, given away, so that the pointers stay in the frame
            v2 = self.name("w")
            lines.insert(0, f"long {v2} = p;")
            lines.insert(1, f"fz_look(&{v2});")
        return lines

    def program(self):
        getattr(self, f"{self.kind}_data")()
        body = getattr(self, self.kind)
        count = self.r.randint(5, 9)
        functions = []
        for n in range(2, count + 2):
            lines = ["uint64_t sum = p;", *body(), "return sum;"]
            functions.append(f"uint64_t func_{n}(uint32_t p)\n{{\n" + "".join(f"    {x}\n" for x in lines) + "}")
        results = [f"uint64_t g_r{n};" for n in range(2, count + 2)]
        calls = "".join(f"    g_r{n} = func_{n}({self.r.randint(0, 9)});\n" for n in range(2, count + 2))
        calls += "".join(f"    g_r{n} += func_{n}({self.r.randint(0, 99)});\n" for n in range(2, count + 2))
        protos = [h.split("\n{")[0] + ";" for h in self.helpers]
        return "\n".join(self.head + self.out + results + protos + self.tables + self.helpers + functions
                         + [f"void func_1(void)\n{{\n{calls}}}"]) + "\n"


def source(seed):
    """The program's text, before preprocessing."""
    return Gaps(seed).program()
