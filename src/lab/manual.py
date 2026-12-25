"""What the manuals leave undefined, written from the manuals (Intel SDM volume 2, AMD APM volume 3) and from nothing
that is being checked.

Our side may answer Undefined for exactly these bits, or a definite value that is what this processor does. Anywhere
else it must give the processor's value.
"""
from cases import AF, CF, M64, OF, PF, SF, ZF

ARITHMETIC = CF | PF | AF | ZF | SF | OF

# Flags that are undefined whatever the operands are.
ALWAYS = {
    "and": AF, "or": AF, "xor": AF, "test": AF,
    "mul": SF | ZF | AF | PF, "imul": SF | ZF | AF | PF,
    "div": ARITHMETIC, "idiv": ARITHMETIC,
    "bt": OF | SF | AF | PF, "bts": OF | SF | AF | PF, "btr": OF | SF | AF | PF, "btc": OF | SF | AF | PF,
    "lzcnt": OF | SF | AF | PF, "tzcnt": OF | SF | AF | PF,
    "bsf": CF | OF | SF | AF | PF, "bsr": CF | OF | SF | AF | PF,
    "andn": AF | PF, "bzhi": AF | PF, "blsi": AF | PF, "blsr": AF | PF, "blsmsk": AF | PF,
    "bextr": AF | SF | PF,
}
SHIFTS = ("shl", "shr", "sar", "rol", "ror", "rcl", "rcr")


def undefined(op, meta, case, processor):
    """(flags, {register: mask}, bytes of memory that may be open) for one case.

    processor is the result of the real processor; only its ZF is used, to tell whether a bit scan had a source of
    zero (ZF is defined there)."""
    if op == "sequence":        # seq.py works out which flags can still be open at the end
        return meta["open"], {}, 0
    op = meta.get("as", op)
    flags = ALWAYS.get(op, 0)
    regs, memory = {}, 0
    if op in SHIFTS or op in ("shld", "shrd"):
        w = meta.get("w", 0)
        if w == 0:
            return flags, regs, memory
        count = meta["count"]
        if count == "cl":
            count = case.regs[1] & 0xFF
        count &= 63 if w == 64 else 31
        if count == 0:
            return 0, regs, memory      # no flag changes: all of them are defined
        if op in ("rol", "ror", "rcl", "rcr"):
            if count != 1:
                flags |= OF
        elif op in ("shl", "shr", "sar"):
            flags |= AF
            if count != 1:
                flags |= OF
            if op != "sar" and count >= w:
                flags |= CF
        elif count > w:                 # shld, shrd: nothing is defined, the destination neither
            flags = ARITHMETIC
            dest = meta["dest"]
            if dest[0] == "r":
                regs[dest[1]] = (1 << dest[2]) - 1
            else:
                memory = dest[1] // 8
        else:
            flags |= AF
            if count != 1:
                flags |= OF
    elif op in ("bsf", "bsr") and processor.flags & ZF:
        # Intel: the destination is undefined. AMD: it is unchanged.
        dest = meta.get("dest")
        if dest:
            regs[dest[1]] = 0xFFFF if dest[2] == 16 else M64
    elif op == "bswap" and meta.get("dest"):
        regs[meta["dest"][1]] = 0xFFFF  # a 16-bit byte swap has an undefined result
    return flags, regs, memory
