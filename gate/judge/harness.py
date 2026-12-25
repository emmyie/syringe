"""Write the driver of a test program: it makes inputs, calls one function and records what happened."""
from .generate import BUFFER, GUARD, bits, ctype, _Printer

SLOTS = 2  # pointer parameters of one type that a function may have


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

    out.append("\nvoid gate_snapshot(void)\n{\n")
    for g in module.globals:
        name = names(g.key)
        if g.kind == "ptr":
            out.append(f'    gate_value("{g.key}", gate_normal({name}));\n')
        else:
            out.append(f'    gate_field("{g.key}", &{name}, sizeof {name});\n')
    out.append("}\n")

    out.append("\nstatic void gate_register(void)\n{\n")
    for g in module.globals:
        out.append(f"    gate_object(&{names(g.key)}, sizeof {names(g.key)});\n")
    for t, slot in buffers:
        out.append(f"    gate_object(gate_buffer_{t}_{slot}, sizeof gate_buffer_{t}_{slot});\n")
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
            # Sometimes two pointers are the same, or one points to a global: a candidate must cope with that.
            out.append("    {\n        uint64_t r = gate_rand() % 10;\n")
            if slot:
                out.append(f"        if (r == 7)\n            {a} = {slot[-1]};\n")
            if big.get(t):
                out.append(f"        if (r >= 8)\n            {a} = &{names(big[t][0].key)}[0];\n")
            out.append("        (void)r;\n    }\n")
            out.append(f'    gate_value("{param.key}", gate_normal({a}));\n')
            slot.append(a)
        out.append("    gate_snapshot();\n")
        for t, slot in buffers:
            out.append(f'    gate_field("buffer_{t}_{slot}", gate_buffer_{t}_{slot}, sizeof gate_buffer_{t}_{slot});\n')
        out.append("    gate_called();\n")
        call = f"{names(f.key)}({', '.join(arguments)})"
        if f.ret is None:
            out.append(f"    {call};\n")
        elif f.ret.startswith("ptr:"):
            out.append(f'    gate_value("return", gate_normal({call}));\n')
        else:
            out.append(f"    {ctype(f.ret)} result = {call};\n")
            out.append('    gate_field("return", &result, sizeof result);\n')
        out.append("    gate_snapshot();\n")
        for t, slot in buffers:
            out.append(f'    gate_field("buffer_{t}_{slot}", gate_buffer_{t}_{slot}, sizeof gate_buffer_{t}_{slot});\n')
        out.append('    gate_value("calls", gate_calls);\n}\n')

    ordered = sorted(module.functions, key=lambda f: int(f.key[1:]))
    out.append("\nstatic void (*const gate_cases[])(void) = {"
               + ", ".join(f"gate_case_{f.key}" for f in ordered) + "};\n")
    out.append(f"""
int main(int argc, char **argv)
{{
    if (argc != 4)
        return 2;
    unsigned long function = strtoul(argv[1], 0, 10);
    uint64_t seed = strtoull(argv[2], 0, 10), count = strtoull(argv[3], 0, 10);
    const char *wanted = getenv("GATE_DETAIL");
    if (function >= {len(ordered)})
        return 2;
    gate_register();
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
    """The constants of each function, with those of the functions it calls."""
    from .generate import used_keys
    result = {}
    for f in sorted(module.functions, key=lambda f: f.level):
        found = set(f.constants)
        for callee in used_keys(module, f)[1]:
            found |= set(result.get(callee.key, ()))
        result[f.key] = sorted(found)[:64]
    return result
