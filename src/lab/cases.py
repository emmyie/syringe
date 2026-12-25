"""The two file formats of the instruction check, and what both sides derive from a case.

Little-endian. A case is a u16 length and then that many bytes:

    u32 form            number of the form the case belongs to
    u8  n, n bytes      the instruction
    u8  window          0: the window above 4 GiB, 1: the window below, 2: one that can only be read
    u8  options         1: a repeated string instruction, 2: gs starts at the window, 4: fs starts at the window,
                        8: the bytes are a sequence of instructions
    u32 seed            of the base state: splitmix64 gives rax..r15, then eight words for each of zmm0..zmm15;
                        rsp is the window + 0x800
    u8  flags           bit 0 to 6: cf pf af zf sf df of
    u8  n, n * (u8 register, u64 value)
    u8  n, n * (u8 register, 16 bytes)          the low half of a zmm register
    u8  n, n * (u16 offset, u8 length, bytes)   bytes of the window that differ from the background
    u8  n, n * u8       only of a sequence: the length of each instruction; bit 7: a planted fault applies to it

A result is a u32 length and then that many bytes:

    u8  status
    u64 rip             of the next instruction, or of the one that faulted
    u64 fault           the address of a memory fault, else 0; for a refused case the reason
    16 * u64            rax..r15
    u8  flags
    u16 mask, 64 bytes for each bit: the zmm registers that changed
    u16 n, n * (u16 offset, u8 value): the bytes of the window that changed, by offset

The Blood side writes the same, followed within the same length by what only it knows (see ours.blood).
"""
import struct

CODE_AT = 0x500000000
WINDOWS = (0x510000000, 0x30000000, 0x520000000)
READONLY = 2
WINDOW_SIZE = 4096
STACK_START = 0x800
OPT_REP, OPT_GS, OPT_FS, OPT_SEQ = 1, 2, 4, 8
M64 = (1 << 64) - 1

STATUS = ["done", "SIGSEGV", "SIGFPE", "SIGILL", "SIGBUS", "int3", "not run", "too many steps",
          "bad encoding", "refused: lift", "bad IR", "interpreter stops", "intrinsic", "decode error"]
DONE, SEGV, FPE, ILL, BUS, BREAK, NOT_RUN, STEPS = range(8)

GPR64 = "rax rcx rdx rbx rsp rbp rsi rdi r8 r9 r10 r11 r12 r13 r14 r15".split()
GPR32 = "eax ecx edx ebx esp ebp esi edi r8d r9d r10d r11d r12d r13d r14d r15d".split()
GPR16 = "ax cx dx bx sp bp si di r8w r9w r10w r11w r12w r13w r14w r15w".split()
GPR8 = "al cl dl bl spl bpl sil dil r8b r9b r10b r11b r12b r13b r14b r15b".split()
HIGH8 = "ah ch dh bh".split()
FLAG_NAMES = "cf pf af zf sf df of".split()
CF, PF, AF, ZF, SF, DF, OF = (1 << i for i in range(7))


def splitmix(state):
    state = (state + 0x9E3779B97F4A7C15) & M64
    z = state
    z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & M64
    z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & M64
    return state, z ^ (z >> 31)


def background():
    return b"".join(struct.pack("<Q", splitmix(i)[1]) for i in range(WINDOW_SIZE // 8))


BACKGROUND = background()


def pack_case(form, code, window, options, seed, flags, regs, xmm, patches, parts=b""):
    body = [struct.pack("<IB", form, len(code)), code, struct.pack("<BBIB", window, options, seed, flags),
            bytes([len(regs)])]
    body += [struct.pack("<BQ", r, v & M64) for r, v in regs.items()]
    body.append(bytes([len(xmm)]))
    body += [bytes([r]) + v for r, v in xmm.items()]
    body.append(bytes([len(patches)]))
    body += [struct.pack("<HB", off, len(data)) + data for off, data in patches]
    if options & OPT_SEQ:
        body.append(bytes([len(parts)]) + parts)
    body = b"".join(body)
    return struct.pack("<H", len(body)) + body


class Case:
    """A case taken apart again, with the whole state it stands for."""

    def __init__(self, raw):
        self.raw = raw
        at = 2
        self.form, n = struct.unpack_from("<IB", raw, at)
        at += 5
        self.code = raw[at:at + n]
        at += n
        self.window, self.options, self.seed, self.flags = struct.unpack_from("<BBIB", raw, at)
        at += 7
        state, self.regs = self.seed, []
        for _ in range(16):
            state, v = splitmix(state)
            self.regs.append(v)
        self.zmm = []
        for _ in range(16):
            words = []
            for _ in range(8):
                state, v = splitmix(state)
                words.append(v)
            self.zmm.append(struct.pack("<8Q", *words))
        self.regs[4] = WINDOWS[self.window] + STACK_START
        n, at = raw[at], at + 1
        for _ in range(n):
            r, v = struct.unpack_from("<BQ", raw, at)
            self.regs[r] = v
            at += 9
        n, at = raw[at], at + 1
        for _ in range(n):
            r = raw[at]
            self.zmm[r] = raw[at + 1:at + 17] + self.zmm[r][16:]
            at += 17
        image = bytearray(BACKGROUND)
        n, at = raw[at], at + 1
        self.patches = []
        for _ in range(n):
            off, length = struct.unpack_from("<HB", raw, at)
            at += 3
            image[off:off + length] = raw[at:at + length]
            self.patches.append((off, raw[at:at + length]))
            at += length
        self.parts = raw[at + 1:at + 1 + raw[at]] if self.options & OPT_SEQ else b""
        self.image = bytes(image)

    @property
    def base(self):
        return WINDOWS[self.window]


def split_records(data, prefix):
    """The records of a case file (prefix 2) or a result file (prefix 4), each with its length in front."""
    out, at, end = [], 0, len(data)
    form = "<H" if prefix == 2 else "<I"
    while at + prefix <= end:
        size = struct.unpack_from(form, data, at)[0] + prefix
        if at + size > end:
            break
        out.append(data[at:at + size])
        at += size
    return out


class Result:
    def __init__(self, raw):
        self.status = raw[4]
        self.rip, self.fault = struct.unpack_from("<QQ", raw, 5)
        self.regs = list(struct.unpack_from("<16Q", raw, 21))
        self.flags = raw[149]
        mask = struct.unpack_from("<H", raw, 150)[0]
        at = 152
        self.zmm = {}
        for i in range(16):
            if mask >> i & 1:
                self.zmm[i] = raw[at:at + 64]
                at += 64
        n = struct.unpack_from("<H", raw, at)[0]
        at += 2
        self.mem = {}
        for _ in range(n):
            off, v = struct.unpack_from("<HB", raw, at)
            self.mem[off] = v
            at += 3
        self.end = at
