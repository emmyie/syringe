"""Write an instruction's text from our flat record alone.

Two uses: it must give exarmo's own text (so nothing was lost or changed on the way into the
record), and it gives the form an assembler reads back (labels as offsets).
"""
import struct

(REG, IMM, FPIMM, LABEL, MEM, LIST, SYSREG, SYSOP, COND, SYMBOL, ZA, TILES, MOD, OTHER) = range(14)
ELEMENT = {0: "", 8: "b", 16: "h", 32: "s", 64: "d", 128: "q"}
MODS = "asr lsl lsr msl mul ror sxtb sxth sxtw sxtx uxtb uxth uxtw uxtx reserved".split()
CONDS = "eq ne cs cc mi pl vs vc hi ls ge lt gt le al nv".split()


class Op:
    __slots__ = ("kind reg_class reg_num reg2_class reg2_num elem lanes elem2 lanes2 pred mod_present "
                 "mod_kind sub aux flags aux2 mod_amount index imm imm2 list list_class name").split()

    def __init__(self, text):
        f = text.split(",", 25)
        v = [int(x) for x in f[:20]]
        (self.kind, self.reg_class, self.reg_num, self.reg2_class, self.reg2_num, self.elem, self.lanes,
         self.elem2, self.lanes2, self.pred, self.mod_present, self.mod_kind, self.sub, self.aux,
         self.flags, self.aux2, self.mod_amount, self.index, self.imm, self.imm2) = v
        self.list = [int(x) for x in f[20:24]]
        self.list_class = int(f[24])
        self.name = f[25]


class Inst:
    __slots__ = ("word status unpredictable flags_written flags_read float_compare branch_kind "
                 "branch_conditional has_target encoding mnemonic_id target mnemonic ops").split()

    def __init__(self, record):
        parts = record.split("|")
        f = parts[0].split(",")
        (self.word, self.status, self.unpredictable, self.flags_written, self.flags_read,
         self.float_compare, self.branch_kind, self.branch_conditional, self.has_target,
         self.encoding, self.mnemonic_id, self.target) = [int(x) for x in f[:12]]
        self.mnemonic = f[12]
        self.ops = [Op(p) for p in parts[1:]]


def reg(cls, num):
    if cls <= 4:
        wide = cls >= 2
        if num == 31:
            if cls in (1, 3):
                return "sp" if wide else "wsp"
            return "xzr" if wide else "wzr"
        if wide and num == 29:
            return "fp"
        if wide and num == 30:
            return "lr"
        return ("x" if wide else "w") + str(num)
    if cls == 15:
        return "zt0"
    if cls == 14:
        return f"za{num}"
    return {5: "b", 6: "h", 7: "s", 8: "d", 9: "q", 10: "v", 11: "z", 12: "p", 13: "pn"}[cls] + str(num)


def arr(elem, lanes):
    if not elem:
        return ""
    return "." + (str(lanes) if lanes else "") + ELEMENT[elem]


def num(v):
    return f"-0x{-v:x}" if v < 0 else f"0x{v:x}"


def modifier(o):
    if not o.mod_present:
        return ""
    return MODS[o.mod_kind] + ("" if o.mod_amount < 0 else f" #{num(o.mod_amount)}")


def with_mod(text, o):
    # "reserved" (a value naming no modifier) and an LSL with no amount are not written.
    if not o.mod_present or o.mod_kind == 14 or o.mod_kind == 1 and o.mod_amount < 0:
        return text
    return f"{text}, {modifier(o)}"


def operand(o, address, relative, mnemonic="", index=0, mnemonic_has_za=False, mnemonic_gp=False, byte_access=False):
    """exarmo's spelling conventions. Where its text leaves a default out, or adds punctuation the
    operand does not carry (braces around a ZA slice, "!" after a counter), the rule is here."""
    k = o.kind
    if k == REG:
        t = reg(o.reg_class, o.reg_num) + arr(o.elem, o.lanes)
        if o.pred:
            t += "/" + chr(o.pred)
        if mnemonic[:3] in ("cpy", "set") and (mnemonic[:3] == "cpy" and index == 2 or mnemonic[:3] == "set" and index == 1):
            t += "!"
        if o.flags & 1:
            inner = reg(o.reg2_class, o.reg2_num)
            if o.index >= 0:
                inner += f", {o.index}" if mnemonic == "psel" else f", #{num(o.index)}"
            t += f"[{inner}]"
        elif o.index >= 0:
            t += f"[{o.index}]"
        if o.mod_present and o.mod_kind >= 6 and o.mod_amount == 0:  # an extend by nothing
            return t + ", " + MODS[o.mod_kind]
        if o.mod_present and o.mod_kind == 1 and o.mod_amount == 0:
            return t
        return with_mod(t, o)
    if k == IMM:
        value = o.imm
        if value < 0 and (mnemonic in ("and", "orr", "eor", "ands", "tst", "eon", "bic", "orn", "dupm", "movi")
                          or mnemonic == "mov" and (mnemonic_gp or not (-128 <= value <= 127 or value % 256 == 0 and value >= -32768))):
            value &= 2**64 - 1
        if o.mod_present and o.mod_kind == 1 and o.mod_amount == 0:
            return "#" + num(value)
        return with_mod("#" + num(value), o)
    if k == FPIMM:
        value = struct.unpack("<d", struct.pack("<q", o.imm2))[0]
        return "#" + repr(value)
    if k == LABEL:
        target = ((address + o.sub) & ~(o.imm2 - 1)) + o.imm
        return "#" + num(o.imm) if relative else num(target & (2**64 - 1))
    if k == MEM:
        t = "[" + reg(o.reg_class, o.reg_num) + arr(o.elem, o.lanes)
        off = ""
        if o.sub == 1:
            if o.imm or o.aux:
                off = "#" + num(o.imm) + (", mul vl" if o.flags & 2 else "")
        elif o.sub == 2 and o.reg2_num == 31 and (o.elem and not o.mod_present or mnemonic.startswith(("ld", "st"))
                                                  and (mnemonic_has_za or o.elem or mnemonic.startswith("ldff"))):
            pass  # [z0.s, xzr] is written [z0.s]
        elif o.sub == 2 and mnemonic == "prfm" and o.mod_amount == 0:
            off = reg(o.reg2_class, o.reg2_num) + ("" if o.mod_kind == 1 else ", " + MODS[o.mod_kind])
        elif o.sub == 3 and mnemonic == "adr" and o.mod_amount == 0:
            off = reg(o.reg2_class, o.reg2_num) + arr(o.elem2, o.lanes2) + ("" if o.mod_kind == 14 else ", " + MODS[o.mod_kind])
        elif o.sub == 2 and o.mod_present and o.mod_amount == 0 and not byte_access:
            # A wider access shifted by nothing: the amount is not written.
            off = reg(o.reg2_class, o.reg2_num) + ("" if o.mod_kind == 1 else ", " + MODS[o.mod_kind])
        elif o.sub in (2, 3):
            off = with_mod(reg(o.reg2_class, o.reg2_num) + arr(o.elem2, o.lanes2), o)
        if o.aux == 2:
            return t + "], " + off
        if off:
            t += ", " + off
        return t + "]" + ("!" if o.aux == 1 else "")
    if k == LIST:
        regs = [reg(o.list_class, o.list[i]) + arr(o.elem, o.lanes) for i in range(o.aux)]
        t = "{" + ", ".join(regs) + "}"
        comma = mnemonic.startswith(("ld2", "ld3", "ld4", "st2", "st3", "st4", "while", "ptrue", "pext")) \
            or mnemonic in ("tbl", "tbx", "tbxq", "tblq", "ext", "splice") \
            or mnemonic == "luti4" and index == 1 and o.aux == 2 or mnemonic == "luti6" and index == 1
        if o.list_class == 11 and not comma and o.aux > 1 and all(o.list[i + 1] == (o.list[i] + 1) % 32 for i in range(o.aux - 1)):
            t = "{" + regs[0] + "-" + regs[-1] + "}"
        return t + (f"[{o.index}]" if o.index >= 0 else "")
    if k in (SYSREG, SYSOP, SYMBOL):
        return o.name if o.name else "#" + num(o.imm)
    if k == COND:
        return CONDS[o.sub]
    if k == ZA:
        if o.sub == 1:
            t = "zt0"
        elif o.sub == 2:
            t = f"za{o.aux}" + (chr(o.pred) if o.pred else "") + arr(o.elem, o.lanes)
        else:
            t = "za" + arr(o.elem, o.lanes)
        inner = [reg(o.reg_class, o.reg_num)] if o.flags & 4 else []
        offset = str(o.imm2)
        if o.index >= 0:
            offset += f":{o.index}"
        inner.append(offset)
        if o.flags & 2:
            inner.append("mul vl")
        if o.aux2:
            inner.append(f"vgx{o.aux2}")
        t += "[" + ", ".join(inner) + "]"
        return "{" + t + "}" if mnemonic.startswith(("ld1", "st1")) else t
    if k == TILES:
        if o.sub == 0xFF:
            return "{za}"
        left, names = o.sub, []
        for suffix, tiles, step in (("h", 2, 0x55), ("s", 4, 0x11), ("d", 8, 0x01)):
            for t in range(tiles):
                if left & (step << t) == step << t:
                    left &= ~(step << t)
                    names.append(f"za{t}.{suffix}")
        return "{" + ", ".join(names) + "}"
    if k == MOD:
        return modifier(o)
    return f"<operand {k}>"


def render(inst, address=0, relative=False):
    if inst.status:
        return ""
    m = inst.mnemonic
    has_za = any(o.kind == ZA for o in inst.ops)
    gp = bool(inst.ops) and inst.ops[0].kind == REG and inst.ops[0].reg_class <= 4
    byte = m.endswith(("b", "sb")) or bool(inst.ops) and inst.ops[0].kind == REG and inst.ops[0].reg_class == 5
    ops = [operand(o, address, relative, m, i, has_za, gp, byte) for i, o in enumerate(inst.ops)]
    if ops and m.endswith(".") and inst.ops[0].kind == COND:  # b.eq is written as one word
        m += ops.pop(0)
    elif m == "bfmlal" and inst.ops[0].kind == SYMBOL:
        m += ops.pop(0)
    elif len(ops) == 2 and inst.ops[0].kind in (COND, SYMBOL) and inst.ops[1].kind in (LABEL, IMM) and m in ("b", "bc", "flt"):
        m += "." + ops.pop(0)
    if m in ("sys", "sysl"):
        first = 1 if m == "sys" else 2
        for i in (first, first + 1):
            ops[i] = f"c{inst.ops[i].imm}"
    if m == "shuh" and inst.ops and not inst.ops[0].imm or m == "tchangeb" and len(ops) == 3 and not inst.ops[2].imm \
            and inst.ops[2].kind == IMM:
        ops.pop()
    ops_in = list(inst.ops)
    if ops and ops_in[-1].kind == MOD and ops_in[-1].mod_kind == 4 and ops_in[-1].mod_amount == 1:
        ops.pop()
        ops_in.pop()
    while ops and ops_in[-1].kind == SYMBOL and not ops_in[-1].name and not ops_in[-1].imm:
        ops.pop()
        ops_in.pop()
    last = ops_in[-1] if ops_in else None
    # Operands at their default value, which the text leaves out.
    if ops and (m == "ret" and ops == ["lr"] or m == "isb" and last.kind in (IMM, SYMBOL) and (last.imm == 15)
                or m == "smstop" and ops == ["#0x3"] or m == "smstart" and ops == ["#0x3"] or m == "gcspopm" and ops == ["xzr"]):
        ops.pop()
    if m == "sysp" and len(ops) > 5 and ops[-2:] == ["xzr", "xzr"]:
        del ops[-2:]
    if m == "irg" and len(ops) == 3 and ops[-1] == "xzr":
        ops.pop()
    if ops and (m == "clrex" and last.imm == 15 or m == "tenter" and len(ops) > 1
                and last.kind == IMM and not last.imm or m in ("ptrue", "ptrues") and ops[-1] == "all"
                or (m.startswith(("sqinc", "sqdec", "uqinc", "uqdec", "inc", "dec", "cnt")) and ops[-1] == "all")
                or m == "sys" and len(ops) == 5 and ops[-1] == "xzr"):
        ops.pop()
    if m == "pmov":
        ops = [o.replace("[0]", "") if o.startswith("z") else o for o in ops]
    if m == "movt":
        ops = [o.replace("zt0[0, mul vl]", "zt0") for o in ops]
    if m == "zero":
        ops = ["{zt0}" if o == "zt0" else o for o in ops]
    if m == "sysp":
        for i in (1, 2):
            ops[i] = f"c{inst.ops[i].imm}"
    return m + (" " + ", ".join(ops) if ops else "")
