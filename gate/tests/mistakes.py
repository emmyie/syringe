"""Hand-written decompiler mistakes, as edits of the perfect answers for the program in data/frozen_module.py.

Each entry is (id, function, kind of mistake, [(old text, new text, which occurrence or "all"), ...]). EQUIVALENT
names the edits that turned out not to change behaviour; they were read through by hand and are not counted.
"""
F = "    /* fall through */\n"

MISTAKES = [
    # ---- wrong width, missing truncation, sign
    ("w01", "f0", "missing truncation before a division",
     [("g5 = (uint16_t)((uint16_t)((uint16_t)((uint32_t)f0_p2)) / (uint16_t)100);", "g5 = (uint16_t)((uint32_t)f0_p2 / 100u);", 1)]),
    ("w02", "f0", "shift count masked to 5 bits instead of 6",
     [("((uint64_t)g2) & 63u", "((uint64_t)g2) & 31u", 1)]),
    ("w03", "f0", "zero-extension for sign-extension of a call argument",
     [("((int32_t)g10[(uint32_t)f0_p2 & 7u])", "((int32_t)(uint16_t)g10[(uint32_t)f0_p2 & 7u])", 1)]),
    ("w04", "f0", "pointer arithmetic scaled by 1 instead of 2",
     [("f0_v3[(uint32_t)f0_p0 & 7u]", "(*(int16_t *)((uint8_t *)f0_v3 + ((uint32_t)f0_p0 & 7u)))", "all")]),
    ("w05", "f2", "loop over an array stops one element early",
     [("f2_v5 != &g7[0] + 16", "f2_v5 != &g7[0] + 15", 1)]),
    ("w06", "f2", "lost sign extension on the way to a 64-bit global",
     [("g0 = ((uint64_t)((uint64_t)f2_v2));", "g0 = (uint64_t)(uint8_t)f2_v2;", 1)]),
    ("w07", "f2", "do-while turned into while (differs when the count is 0)",
     [("        do {\n", "        while (f2_v6 < f2_v6_end) {\n", 1),
      ("        } while (++f2_v6 < f2_v6_end);\n", "            ++f2_v6;\n        }\n", 1)]),
    ("w08", "f2", "call moved before the store that precedes it",
     [("            ext_note(((int32_t)f2_v2), (uint64_t)((uint64_t)((uint64_t)((int8_t)g7[(uint32_t)f2_v3 & 15u])) + (uint64_t)((uint64_t)g7[(uint32_t)f2_v3 & 15u])));\n", "", 1),
      ("            g7[(uint32_t)f2_v6 & 15u] = ", "            ext_note(((int32_t)f2_v2), (uint64_t)((uint64_t)((uint64_t)((int8_t)g7[(uint32_t)f2_v3 & 15u])) + (uint64_t)((uint64_t)g7[(uint32_t)f2_v3 & 15u])));\n            g7[(uint32_t)f2_v6 & 15u] = ", 1)]),
    ("w09", "f2", "logical shift for arithmetic shift",
     [("(int32_t)((int32_t)g6[(uint32_t)9U & 15u] >> ", "(int32_t)((uint32_t)g6[(uint32_t)9U & 15u] >> ", 1)]),
    ("w10", "f2", "signed division for unsigned",
     [("(uint8_t)((uint8_t)((uint8_t)f2_v2) / (uint8_t)125)", "(uint8_t)((int8_t)f2_v2 / (int8_t)125)", 1)]),
    ("w11", "f2", "return inside a loop turned into break",
     [("return ((int16_t)f2_v2);", "break;", 1)]),
    ("w12", "f2", "< for <=", [("(f2_p0 <= (int32_t)", "(f2_p0 < (int32_t)", 1)]),
    ("w13", "f2", "constant loop bound off by one", [("f2_v7 < 12U", "f2_v7 < 11U", 1)]),
    ("w14", "f2", "shift count masked to 5 bits instead of 6",
     [("((int64_t)f2_v1)) & 63u)", "((int64_t)f2_v1)) & 31u)", 1)]),
    ("w15", "f3", "missing switch case", [("    case 4u:\n        g5 = ", "    case 104u:\n        g5 = ", 1)]),
    ("w16", "f3", "fall-through turned into break", [(F + "    case 3u:", "    break;\n    case 3u:", 1)]),
    ("w17", "f3", "< for <=", [("((uint16_t)6 <= ((uint16_t)f3_p5))", "((uint16_t)6 < ((uint16_t)f3_p5))", 1)]),
    ("w18", "f3", "signed remainder for unsigned",
     [("(uint32_t)((uint32_t)f3_p2) % (uint32_t)((((uint32_t)f3_v3) & 126) | 1)",
       "(uint32_t)((int32_t)f3_p2 % (int32_t)((((uint32_t)f3_v3) & 126) | 1))", 1)]),
    ("w19", "f3", "zero-extension for sign-extension of a multiplication operand",
     [("(uint64_t)g9[(uint32_t)f3_v3 & 7u]", "(uint64_t)(uint32_t)g9[(uint32_t)f3_v3 & 7u]", 1)]),
    ("w20", "f3", "zero-extension for sign-extension in the returned sum",
     [("+ (uint64_t)((uint64_t)f3_p1)) + ", "+ (uint64_t)(uint32_t)f3_p1) + ", 1)]),
    ("w21", "f4", "lost early return", [("                        return;\n", "", 1)]),
    ("w22", "f4", "break turned into continue", [("            break;\n        }\n        for (uint32_t f4_v7", "            continue;\n        }\n        for (uint32_t f4_v7", 1)]),
    ("w23", "f4", "<= for < in a loop bound", [("f4_v7 < 12U", "f4_v7 <= 12U", 1)]),
    ("w24", "f4", "lost store to a global on a rare path",
     [("                g1 = (int32_t)((uint32_t)g1 - (uint32_t)((int32_t)f4_v3));\n", "", 1)]),
    ("w25", "f4", "dropped call on a rare path",
     [("        ext_cold((uint32_t)(0u - (uint32_t)(uint32_t)((uint32_t)4U * (uint32_t)((uint32_t)f4_v4))));\n", "", 1)]),
    ("w26", "f4", "64-bit comparison narrowed to 32 bits",
     [("(((uint64_t)f4_v1) == ((uint64_t)f4_v3))", "(((uint32_t)f4_v1) == ((uint32_t)f4_v3))", 1)]),
    ("w27", "f5", "signed remainder for unsigned",
     [("(uint32_t)((uint32_t)f5_v1) % (uint32_t)3", "(uint32_t)((int32_t)f5_v1 % 3)", 1)]),
    ("w28", "f5", "two call arguments swapped",
     [("ext_note(((int32_t)f5_p1), ((uint64_t)g7[(uint32_t)15U & 15u]));",
       "ext_note(((int32_t)g7[(uint32_t)15U & 15u]), ((uint64_t)f5_p1));", 1)]),
    ("w29", "f6", "lost store to a global", [("    g2 = f6_v1;\n", "", 1)]),
    ("w30", "f6", "pointer index mask too narrow", [("f6_q0[(uint32_t)f6_p2 & 15u] = ((int32_t)", "f6_q0[(uint32_t)f6_p2 & 7u] = ((int32_t)", 1)]),
    ("w31", "f7", "zero-extension for sign-extension before a shift",
     [("(int32_t)((int32_t)g3) >> ", "(int32_t)((int32_t)(uint16_t)g3) >> ", 1)]),
    ("w32", "f7", "lost write to a parameter variable",
     [("        f7_p0 = (uint64_t)((uint64_t)f7_p0 - (uint64_t)((uint64_t)f7_p1));\n", "", 1)]),
    ("w33", "f7", "signed remainder by 16 turned into a mask",
     [(") % (int16_t)16);", ") & (int16_t)15);", 1)]),
    ("w34", "f7", "reads the neighbouring element", [("f7_q0[(uint32_t)5U & 15u]", "f7_q0[(uint32_t)6U & 15u]", 1)]),
    ("w35", "f7", "> for >=", [("(f7_p1 >= (uint8_t)", "(f7_p1 > (uint8_t)", 1)]),
    ("w36", "f8", "missing switch case", [("    case 7u:\n        g1 = ", "    case 107u:\n        g1 = ", 1)]),
    ("w37", "f8", "fall-through turned into break", [(F + "    case 6u:\n        if", "    break;\n    case 6u:\n        if", 1)]),
    ("w38", "f8", "constant loop bound off by one", [("f8_v4 = 12U", "f8_v4 = 11U", 1)]),
    ("w39", "f8", "wrong address passed to an outside function", [("ext_peek(&g7[6], 10 * sizeof *g7)", "ext_peek(&g7[7], 9 * sizeof *g7)", 1)]),
    ("w40", "f8", "%lld printed as %llu", [('"x %lld\\n"', '"x %llu\\n"', 1)]),
    ("w41", "f9", "lost store through a global pointer", [("    g9[(uint32_t)f9_v1 & 7u] = g1;\n", "", 1)]),
    ("w42", "f11", "pointer index mask too narrow in a return value",
     [("return &g7[(uint32_t)f11_v4 & 15u];", "return &g7[(uint32_t)f11_v4 & 7u];", 1)]),
    ("w43", "f11", "returned pointer scaled by 1 instead of 2",
     [("    return &g7[(uint32_t)f11_v2 & 15u];\n}", "    return (int16_t *)((uint8_t *)g7 + ((uint32_t)f11_v2 & 15u));\n}", 1)]),
    ("w44", "f13", "<= for < in an inner loop", [("f13_v5 < 10U", "f13_v5 <= 10U", 1)]),
    ("w45", "f13", "64-bit value truncated to 32 bits before a store",
     [("g8[(uint32_t)f13_p1 & 3u] = ((int64_t)g0);", "g8[(uint32_t)f13_p1 & 3u] = (int64_t)(uint32_t)g0;", 1)]),
    ("w46", "f14", "do-while turned into a for loop (differs when the count is 0)",
     [("        do {\n", "        for (; f14_v5 < f14_v5_end; ++f14_v5) {\n", 1),
      ("        } while (++f14_v5 < f14_v5_end);\n", "        }\n", 1)]),
    ("w47", "f15", "fall-through turned into break", [(F + "            case 2u:", "                break;\n            case 2u:", 1)]),
    ("w48", "f15", "two stores through a pointer in the wrong order",
     [("    f15_q0[(uint32_t)f15_v2 & 15u] = (int32_t)-1733661344;\n", "", 1),
      ("    f15_q0[(uint32_t)f15_p0 & 15u] = (int32_t)", "    f15_q0[(uint32_t)f15_v2 & 15u] = (int32_t)-1733661344;\n    f15_q0[(uint32_t)f15_p0 & 15u] = (int32_t)", 1)]),
    ("w49", "f16", "signed comparison for unsigned",
     [("(((uint64_t)f16_v5[(uint32_t)f16_p0 & 7u]) > ((uint64_t)g6[(uint32_t)15U & 15u]))",
       "(((int64_t)f16_v5[(uint32_t)f16_p0 & 7u]) > ((int64_t)g6[(uint32_t)15U & 15u]))", 1)]),
    ("w50", "f18", "unsigned remainder for signed",
     [("% (int32_t)(-3 - (int)((int32_t)((uint32_t)f18_p2 ^ (uint32_t)((int32_t)f18_p1)) & 7)))",
       "% (uint32_t)(-3 - (int)((int32_t)((uint32_t)f18_p2 ^ (uint32_t)((int32_t)f18_p1)) & 7)))", 1)]),
    ("w51", "f10", "call moved after a loop that writes through a pointer",
     [("    f10_v2 = (int32_t)ext_get((uint32_t)((uint32_t)((uint32_t)f10_p0) % (uint32_t)7));\n", "", 1),
      ("    if ((int32_t)(((int16_t)f10_p6) >= ", "    f10_v2 = (int32_t)ext_get((uint32_t)((uint32_t)((uint32_t)f10_p0) % (uint32_t)7));\n    if ((int32_t)(((int16_t)f10_p6) >= ", 1)]),

    # ---- uninitialised variables: the decompiler lost the store that initialises a local
    ("u01", "f1", "local never initialised", [("uint8_t f1_v1 = (uint8_t)255;", "uint8_t f1_v1;", 1)]),
    ("u02", "f2", "accumulator never initialised", [("int8_t f2_v2 = (int8_t)-48;", "int8_t f2_v2;", 1)]),
    ("u03", "f12", "local never initialised", [("uint8_t f12_v1 = (uint8_t)4;", "uint8_t f12_v1;", 1)]),
    ("u04", "f17", "local never initialised", [("int16_t f17_v4 = (int16_t)-3992;", "int16_t f17_v4;", 1)]),
    ("u05", "f18", "local never initialised", [("int32_t f18_v1 = (int32_t)-3;", "int32_t f18_v1;", 1)]),
    ("u06", "f15", "local never initialised", [("uint64_t f15_v4 = 16ULL;", "uint64_t f15_v4;", 1)]),
    ("u07", "f7", "local never initialised", [("int32_t f7_v2 = (int32_t)-193481383;", "int32_t f7_v2;", 1)]),
    ("u08", "f1", "local array never initialised",
     [("uint8_t f1_v4[16] = {(uint8_t)1, (uint8_t)14, (uint8_t)232, (uint8_t)18, (uint8_t)18, (uint8_t)5, (uint8_t)211, (uint8_t)250, (uint8_t)8, (uint8_t)3, (uint8_t)128, (uint8_t)129, (uint8_t)85, (uint8_t)126, (uint8_t)3, (uint8_t)19};",
       "uint8_t f1_v4[16];", 1)]),

    # ---- reads and writes past an array
    ("p01", "f17", "reads past a local array",
     [("f17_v5[(uint32_t)f17_v1 & 15u])) & (uint32_t)4U", "f17_v5[(uint32_t)f17_v1 & 31u])) & (uint32_t)4U", 1)]),
    ("p02", "f12", "writes past a local array",
     [("f12_v3[(uint32_t)f12_p3 & 15u] = ", "f12_v3[(uint32_t)f12_p3 & 31u] = ", 1)]),

    # ---- wrong parameter types: the callee trusts register bits above the parameter's width
    ("t01", "f5", "uint8_t parameter declared as uint32_t and used untruncated",
     [("int16_t f5(uint32_t f5_p0, uint8_t f5_p1)", "int16_t f5(uint32_t f5_p0, uint32_t f5_p1)", 1),
      ("int16_t f5_v1 = ((int16_t)f5_p1);", "int16_t f5_v1 = (int16_t)f5_p1;", 1)]),
    ("t02", "f7", "uint8_t parameter declared as uint32_t",
     [("int8_t f7(int32_t *f7_q0, uint64_t f7_p0, uint8_t f7_p1, int16_t f7_p2)",
       "int8_t f7(int32_t *f7_q0, uint64_t f7_p0, uint32_t f7_p1, int16_t f7_p2)", "all")]),
    ("t03", "f12", "uint16_t and int16_t parameters declared as 32-bit",
     [("int8_t f12(uint16_t f12_p0, uint32_t f12_p1, int16_t f12_p2,", "int8_t f12(uint32_t f12_p0, uint32_t f12_p1, int32_t f12_p2,", "all")]),
    ("t04", "f14", "uint16_t parameter declared as uint64_t",
     [("uint32_t f14(int16_t *f14_q0, uint16_t f14_p0, int32_t *f14_q1)", "uint32_t f14(int16_t *f14_q0, uint64_t f14_p0, int32_t *f14_q1)", "all")]),
]


# A second set, all at places nested at least two blocks deep, chosen without looking at which code runs.
def one(label, function, kind, old, new):
    return (label, function, kind, [(old, new, 1)])


DEEP = [
    one("d01", "f1", "< for <=", "(((int16_t)f1_q1[(uint32_t)0U & 15u]) <= ((int16_t)f1_p0))", "(((int16_t)f1_q1[(uint32_t)0U & 15u]) < ((int16_t)f1_p0))"),
    one("d02", "f1", "<= for <", "(g5 < (uint16_t)", "(g5 <= (uint16_t)"),
    ("d03", "f1", "two assignments in the wrong order", [("            f1_v1 = ((uint8_t)f1_p1);\n", "", 1),
        ("            f1_p1 = ((uint32_t)f1_v3);\n", "            f1_v1 = ((uint8_t)f1_p1);\n            f1_p1 = ((uint32_t)f1_v3);\n", 1)]),
    one("d04", "f1", "unsigned comparison for signed", "(f1_p0 >= ((int8_t)f1_p1))", "((uint8_t)f1_p0 >= (uint8_t)f1_p1)"),
    one("d05", "f1", "lost store to a global pointer in a loop", "g10 = &g7[(uint32_t)f1_v2 & 7u];", ";"),
    one("d06", "f4", "logical shift for arithmetic shift", "(int16_t)((int16_t)((int16_t)g9[(uint32_t)5U & 7u]) >> ", "(int16_t)((uint16_t)g9[(uint32_t)5U & 7u] >> "),
    one("d07", "f4", "signed remainder for unsigned", "(uint16_t)((uint16_t)((uint16_t)f4_p1) % (uint16_t)3)", "(uint16_t)((int16_t)f4_p1 % 3)"),
    ("d08", "f4", "store moved in front of the call", [("                    f4_v4 = (int16_t)ext_get(((uint32_t)g6[(uint32_t)f4_v2 & 15u]));\n                    g7[(uint32_t)f4_v1 & 15u] = (int16_t)((int16_t)((int16_t)g0) >> ((uint32_t)(int16_t)256 & 15u));\n",
        "                    g7[(uint32_t)f4_v1 & 15u] = (int16_t)((int16_t)((int16_t)g0) >> ((uint32_t)(int16_t)256 & 15u));\n                    f4_v4 = (int16_t)ext_get(((uint32_t)g6[(uint32_t)f4_v2 & 15u]));\n", 1)]),
    one("d09", "f6", "index mask too wide, reads past the array", "g3 = f6_v5[(uint32_t)f6_v3 & 7u];", "g3 = f6_v5[(uint32_t)f6_v3 & 15u];"),
    one("d10", "f6", "<= for <", "< (uint32_t)((uint32_t)((uint32_t)2U) / (uint32_t)7))", "<= (uint32_t)((uint32_t)((uint32_t)2U) / (uint32_t)7))"),
    one("d11", "f6", "unsigned comparison for signed", "(((int8_t)f6_p1) > (int8_t)-99)", "(((uint8_t)f6_p1) > (uint8_t)-99)"),
    one("d12", "f6", "lost assignment in a loop", "f6_v3 = ((uint64_t)f6_v6);", ";"),
    one("d13", "f8", "operands of a subtraction swapped", "(uint32_t)(int16_t)-4614 - (uint32_t)((int16_t)f8_p1)", "(uint32_t)((int16_t)f8_p1) - (uint32_t)(int16_t)-4614"),
    one("d14", "f8", "unsigned comparison for signed", "(((int64_t)f8_p0) < (int64_t)((int64_t)((int64_t)g7[", "(((uint64_t)f8_p0) < (uint64_t)((int64_t)((int64_t)g7["),
    one("d15", "f8", "signed comparison for unsigned", "(((uint8_t)g6[(uint32_t)f8_p1 & 15u]) <= f8_v2)", "(((int8_t)g6[(uint32_t)f8_p1 & 15u]) <= (int8_t)f8_v2)"),
    one("d16", "f8", "missing truncation to 8 bits", "((uint8_t)((uint32_t)((uint8_t)f8_p0) << ((uint32_t)((uint8_t)f8_p0) & 7u)) != ", "(((uint32_t)((uint8_t)f8_p0) << ((uint32_t)((uint8_t)f8_p0) & 7u)) != "),
    one("d17", "f12", "logical shift for arithmetic shift", "(int8_t)((int8_t)((int8_t)f12_p0) >> ((uint32_t)((int8_t)g5) & 7u))", "(int8_t)((uint8_t)f12_p0 >> ((uint32_t)((int8_t)g5) & 7u))"),
    one("d18", "f12", "unsigned division for signed", "((int32_t)((int32_t)f12_v4) / (int32_t)-5)", "((uint32_t)f12_v4 / (uint32_t)-5)"),
    one("d19", "f13", "comparison narrowed to 16 bits", "(((uint32_t)g3) != 529538539U)", "(((uint16_t)g3) != (uint16_t)529538539U)"),
    one("d20", "f13", "unsigned remainder for signed", "% (int32_t)(-3 - (int)(((int32_t)g8[(uint32_t)f13_p2 & 3u]) & 7))", "% (uint32_t)(-3 - (int)(((int32_t)g8[(uint32_t)f13_p2 & 3u]) & 7))"),
    one("d21", "f13", "lost negation in a return value", "return (int32_t)(0u - (uint32_t)((int32_t)f13_p3));", "return (int32_t)((uint32_t)((int32_t)f13_p3));"),
    one("d22", "f13", "unsigned division for signed", "(int16_t)((int16_t)((int16_t)f13_v1) / (int16_t)-125)", "(int16_t)((uint16_t)f13_v1 / (uint16_t)-125)"),
    one("d23", "f17", "lost write to a parameter on a path", "f17_p7 = (int32_t)((int32_t)(int32_t)6 / (int32_t)-5);", ";"),
    one("d24", "f17", "division by a constant rebuilt wrongly", "/ (uint64_t)3ULL));", "/ (uint64_t)6ULL));"),
    one("d25", "f17", "<= for <", "(uint32_t)((uint16_t)f17_v2)) < ((uint16_t)(int64_t)", "(uint32_t)((uint16_t)f17_v2)) <= ((uint16_t)(int64_t)"),
    one("d26", "f5", "operands of a subtraction swapped", "(uint32_t)(uint16_t)7 - (uint32_t)((uint16_t)g6[(uint32_t)f5_v2 & 15u])", "(uint32_t)((uint16_t)g6[(uint32_t)f5_v2 & 15u]) - (uint32_t)(uint16_t)7"),
    one("d27", "f15", "sign extension for zero extension in an early return", "return ((int16_t)f15_p1);", "return (int16_t)(int8_t)f15_p1;"),
    one("d28", "f16", "lost store to a global on a rare path", "g4 = ((uint32_t)g6[(uint32_t)f16_p2 & 15u]);\n", "\n"),
]

# Edits that turned out not to change behaviour. They were read through by hand; they are not counted.
EQUIVALENT = {
    "w22": "once the break condition is true nothing in the loop can make it false, so continue only spins",
    "w44": "the loop body writes the same values each time and the early return fires in the first round or never",
    "d09": "the value read is overwritten before it is used (it still reads past the array)",
    "d19": "the only use of the comparison is ANDed with the loop counter, which is 0 there",
    "d24": "the result is stored in a local that is never read again",
    "d26": "unreachable: needs p0 odd and p0 a multiple of 4",
    "d28": "unreachable: the switch selector is always 7",
}


def apply(source, edits, label):
    """The source with the edits of one mistake; an edit that does not fit is an error."""
    for old, new, which in edits:
        parts = source.split(old)
        if len(parts) - 1 < (1 if which == "all" else which):
            raise ValueError(f"{label}: {old!r} is not in the text")
        if which == "all":
            source = new.join(parts)
        else:
            source = old.join(parts[:which]) + new + old.join(parts[which:])
    return source
