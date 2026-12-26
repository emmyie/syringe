"""Write the driver of a test program: it makes inputs, calls one function and records what happened."""
from .generate import BUFFER, GUARD, bits, ctype, _Printer

SLOTS = 2  # pointer parameters of one type that a function may have
PAGE = 4096


def driver_source(module, names, constants):
    """constants maps a function key to the numbers that appear in it (and in what it calls)."""
    p = _Printer(module, names)
    buffer_types = sorted({param.type for f in module.functions for param in f.params if param.kind == "ptr"})
    big = {t: [g for g in module.globals if g.kind == "array" and g.type == t and g.length >= BUFFER]
           for t in {g.type for g in module.globals}}
    out = ['#include <stdlib.h>\n#include <string.h>\n#include "gate_rt.h"\n']
    out += [f"extern {p.global_declaration(g)};\n" for g in module.globals]
    out += [f"{p.signature(f)};\n" for f in module.functions]
    buffers = [(t, slot) for t in buffer_types for slot in range(SLOTS)]
    out += [f"static {ctype(t)} gate_buffer_{t}_{slot}[{BUFFER + 2 * GUARD}];\n" for t, slot in buffers]
    # A pointer argument sometimes ends where a page ends: what it may use is its last element, and builds that
    # close the next page stop an answer that reads or writes further. The guard in front is recorded as ever.
    for t, slot in buffers:
        out.append(f"static unsigned char gate_edge_{t}_{slot}[{3 * PAGE}] __attribute__((aligned({PAGE})));\n"
                   f"static int gate_edge_used_{t}_{slot};\n")

    def edge(t, slot):
        return f"(({ctype(t)} *)(gate_edge_{t}_{slot} + {2 * PAGE}) - {BUFFER + GUARD})"

    # Every global and every buffer: taken before the call, after it, and at each call to an outside function.
    out.append("\nvoid gate_snapshot(void)\n{\n")
    for g in module.globals:
        name = names(g.key)
        if g.kind == "ptr":
            out.append(f'    gate_value("{g.key}", gate_normal({name}));\n')
        else:
            out.append(f'    gate_field("{g.key}", &{name}, sizeof {name});\n')
    for t, slot in buffers:
        out.append(f'    gate_field("buffer_{t}_{slot}", gate_buffer_{t}_{slot}, sizeof gate_buffer_{t}_{slot});\n')
    for t, slot in buffers:
        out.append(f'    if (gate_edge_used_{t}_{slot}) gate_field("edge_{t}_{slot}", {edge(t, slot)}, '
                   f'{BUFFER + GUARD} * sizeof({ctype(t)}));\n')
    out.append("}\n")

    # What code outside may do to them, after half of its calls: each global changes one time in four, an array in all
    # its elements. A pointer still points into an array that is large enough.
    out.append("\nvoid gate_disturb(uint64_t from)\n{\n    if (gate_next(&from) % 2)\n        return;\n")
    for g in module.globals:
        name = names(g.key)
        out.append("    if (gate_next(&from) % 4 == 0)")
        if g.kind == "scalar":
            out.append(f"\n        {name} = ({ctype(g.type)})gate_other(&from);\n")
        elif g.kind == "array":
            out.append(f"\n        for (unsigned i = 0; i < {g.length}; i++)\n"
                       f"            {name}[i] = ({ctype(g.type)})gate_other(&from);\n")
        else:
            arrays = big[g.type]
            choices = ", ".join(f"&{names(a.key)}[0]" for a in arrays)
            out.append(f" {{\n        {ctype(g.type)} *choice[] = {{{choices}}};\n"
                       f"        {name} = choice[gate_next(&from) % {len(arrays)}];\n"
                       f"        {name} += gate_next(&from) % 8;\n    }}\n")
    out.append("}\n")

    out.append("\nstatic void gate_register(void)\n{\n")
    for g in module.globals:
        out.append(f"    gate_object(&{names(g.key)}, sizeof {names(g.key)});\n")
    for t, slot in buffers:
        out.append(f"    gate_object(gate_buffer_{t}_{slot}, sizeof gate_buffer_{t}_{slot});\n")
    for t, slot in buffers:
        out.append(f"    gate_object({edge(t, slot)}, {BUFFER + GUARD} * sizeof({ctype(t)}));\n"
                   f"    gate_fence(gate_edge_{t}_{slot} + {2 * PAGE});\n")
    for g in module.globals:
        out.append(f"    gate_fence((const char *)&{names(g.key)} + sizeof {names(g.key)});\n")
    out.append("}\n")

    out.append("\nstatic void gate_reset(const uint64_t *k, unsigned nk)\n{\n")
    for g in module.globals:
        name = names(g.key)
        if g.kind == "scalar":
            out.append(f"    {name} = ({ctype(g.type)})gate_pick({bits(g.type)}, k, nk);\n")
        elif g.kind == "array":
            out.append(f"    for (unsigned i = 0; i < {g.length}; i++)\n"
                       f"        {name}[i] = ({ctype(g.type)})gate_pick({bits(g.type)}, k, nk);\n")
    for g in module.globals:
        if g.kind == "ptr":
            arrays = big[g.type]
            choices = ", ".join(f"&{names(a.key)}[0]" for a in arrays)
            out.append(f"    {{\n        {ctype(g.type)} *choice[] = {{{choices}}};\n"
                       f"        {names(g.key)} = choice[gate_rand() % {len(arrays)}] + gate_rand() % 8;\n    }}\n")
    for t, slot in buffers:
        out.append(f"    for (unsigned i = 0; i < {BUFFER + 2 * GUARD}; i++)\n"
                   f"        gate_buffer_{t}_{slot}[i] = ({ctype(t)})gate_pick({bits(t)}, k, nk);\n")
    for t, slot in buffers:
        out.append(f"    gate_edge_used_{t}_{slot} = 0;\n")
    out.append("}\n")

    for f in module.functions:
        values = sorted(constants[f.key]) or [0]
        out.append(f"\nstatic const uint64_t gate_constants_{f.key}[] = {{"
                   + ", ".join(f"{v}ULL" for v in values) + "};\n")
        out.append(f"static void gate_case_{f.key}(void)\n{{\n")
        out.append(f"    const uint64_t *k = gate_constants_{f.key};\n    unsigned nk = {len(values)};\n")
        out.append("    gate_reset(k, nk);\n")
        arguments, used = [], {}
        for i, param in enumerate(f.params):
            a = f"a{i}"
            arguments.append(a)
            t = param.type
            if param.kind == "val":
                out.append(f"    {ctype(t)} {a} = ({ctype(t)})gate_pick({bits(t)}, k, nk);\n")
                out.append(f'    gate_value("{param.key}", (uint64_t){a});\n')
                continue
            slot = used.setdefault(t, [])
            out.append(f"    {ctype(t)} *{a} = gate_buffer_{t}_{len(slot)} + {GUARD};\n")
            # Sometimes two pointers are the same or overlap in part, or one points into a global: a candidate must
            # cope with that. A function uses at most 16 elements from a pointer, so up to 7 further on or back
            # stays inside the buffer and its guards.
            out.append("    {\n        uint64_t r = gate_rand() % 12;\n")
            if slot:
                before, first = slot[-1], f"gate_buffer_{t}_{len(slot) - 1} + {GUARD}"
                out.append(f"        if (r == 7)\n            {a} = {before};\n")
                out.append(f"        if ((r == 5 || r == 6 || r == 10) && {before} == {first})\n"
                           f"            {a} = {before} + (r == 5 ? -1 : 1) * (int)(1 + gate_rand() % 7);\n")
            if big.get(t):
                length = big[t][0].length
                further = f" + gate_rand() % {length - BUFFER + 1}" if length > BUFFER else ""
                out.append(f"        if (r == 8 || r == 9)\n            {a} = &{names(big[t][0].key)}[0]{further};\n")
            n = len(slot)
            out.append(f"        if (r == 11) {{\n"
                       f"            memcpy({edge(t, n)}, gate_buffer_{t}_{n}, sizeof gate_buffer_{t}_{n} "
                       f"- {GUARD} * sizeof({ctype(t)}));\n"
                       f"            {a} = {edge(t, n)} + {GUARD};\n"
                       f"            gate_edge_used_{t}_{n} = 1;\n        }}\n")
            out.append("        (void)r;\n    }\n")
            out.append(f'    gate_value("{param.key}", gate_normal({a}));\n')
            slot.append(a)
        out.append("    gate_snapshot();\n")
        out.append("    gate_called();\n")
        # The function is called as a caller would that leaves anything above the width of each parameter.
        # A volatile pointer keeps the compiler from turning this back into an ordinary call.
        passed = []
        for i, (a, param) in enumerate(zip(arguments, f.params)):
            passed.append(f"(uint64_t)(uintptr_t){a}" if param.kind == "ptr"
                          else f"gate_argument((uint64_t){a}, {bits(param.type)})")
        kind = "void" if f.ret is None else "uint64_t"
        types = ", ".join(["uint64_t"] * len(passed)) or "void"
        out.append(f"    {kind} (*volatile target)({types}) = ({kind} (*)({types}))(void (*)(void)){names(f.key)};\n")
        call = f"target({', '.join(passed)})"
        if f.ret is None:
            out.append(f"    {call};\n")
        elif f.ret.startswith("ptr:"):
            out.append(f'    gate_value("return", gate_normal((const void *)(uintptr_t)gate_result({call})));\n')
        else:
            out.append(f"    {ctype(f.ret)} result = ({ctype(f.ret)})gate_result({call});\n")
            out.append('    gate_field("return", &result, sizeof result);\n')
        out.append("    gate_snapshot();\n")
        out.append('    gate_value("calls", gate_calls);\n}\n')

    ordered = sorted(module.functions, key=lambda f: int(f.key[1:]))
    out.append("\nstatic void (*const gate_cases[])(void) = {"
               + ", ".join(f"gate_case_{f.key}" for f in ordered) + "};\n")
    out.append(f"""
int main(int argc, char **argv)
{{
    /* The last three arguments: some emulators put another name in front of them. */
    if (argc < 4)
        return 2;
    argv += argc - 4;
    unsigned long function = strtoul(argv[1], 0, 10);
    uint64_t seed = strtoull(argv[2], 0, 10), count = strtoull(argv[3], 0, 10);
    const char *wanted = getenv("GATE_DETAIL");
    if (function >= {len(ordered)})
        return 2;
    gate_register();
    gate_options();
    gate_load(count);
    /* A run cut short: the same inputs as the first ones of the whole run. */
    if (getenv("GATE_STOP") && strtoull(getenv("GATE_STOP"), 0, 10) < count)
        count = strtoull(getenv("GATE_STOP"), 0, 10);
    if (gate_guide && getenv("GATE_GUIDE"))
        return gate_guide(gate_cases[function], seed, strtoull(getenv("GATE_GUIDE"), 0, 10));
    for (uint64_t i = 0; i < count; i++) {{
        gate_case_begin(i, wanted && strtoull(wanted, 0, 10) == i);
        gate_seed(seed + i * 0x2545F4914F6CDD1DULL);
        gate_cases[function]();
        gate_case_end(i);
    }}
    gate_done(count);
    return 0;
}}
""")
    return "".join(out)


def function_constants(module):
    """The constants in the source of each function and of the functions it calls, at most 96 of them."""
    from .generate import used_keys, constants_in
    found, result = {}, {}
    for f in sorted(module.functions, key=lambda f: f.level):
        mine = set(f.constants) | constants_in(f)
        for callee in used_keys(module, f)[1]:
            mine |= found[callee.key]
        found[f.key] = mine
        ordered = sorted(mine)
        # Too many: keep an even spread, not the smallest.
        result[f.key] = ordered if len(ordered) <= 96 else [ordered[i * len(ordered) // 96] for i in range(96)]
    return result
