/* The native runner: runs one x86-64 instruction from a given state on this processor and records the state after it.
 *
 *     nrun < cases > results
 *
 * Both formats are described in gen.py. Tests only; meant to run inside a sandbox (compare.py starts it in bubblewrap).
 *
 * A case can also be a sequence: several instructions in a row, run one at a time, each of them checked against the
 * state it starts from, until the address after the last one or one outside them is reached.
 *
 * How one case runs: the whole program lives inside signal handlers. A handler writes the state of the next case into
 * its signal context, with the trap flag set, and returns. The kernel loads that state, the processor runs exactly the
 * one instruction, and the single-step trap (or the fault) brings control back with the state after it.
 *
 * Safety: an instruction runs only if its opcode is on the list below and every byte it could touch lies either in the
 * case's memory window, in the unmapped room around it, or at an address that can never be written. After setup a
 * seccomp filter allows nothing but write and exit, and kills the process for any system call made from the code page.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <linux/audit.h>
#include <linux/filter.h>
#include <linux/seccomp.h>
#include <signal.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <ucontext.h>
#include <unistd.h>
#include <cpuid.h>
#include <immintrin.h>

#define CODE_AT 0x500000000ull
#define WINDOW_HIGH 0x510000000ull
#define WINDOW_LOW 0x30000000ull
#define WINDOW_READONLY 0x520000000ull
#define WINDOW_SIZE 4096u
#define GUARD 0x10000ull
#define STACK_START 0x800u
#define REP_MAX 600u
#define SEQ_MAX 4000u

enum { OPT_REP = 1, OPT_GS = 2, OPT_FS = 4, OPT_SEQ = 8 };
enum { ST_DONE = 0, ST_SEGV = 1, ST_FPE = 2, ST_ILL = 3, ST_BUS = 4, ST_BREAK = 5, ST_REFUSED = 6, ST_STEPS = 7 };

/* What memory an opcode touches beside its ModRM operand. */
enum {
    NO = 0,      /* not on the list */
    PL,          /* nothing hidden */
    PUSH, POP, PUSHRM, POPRM, LEAVE, ENTER, POPF,
    STR_SD, STR_D, STR_S, MOFFS, XLAT, BITS, MASKMOV
};
#define M 1u  /* has a ModRM byte */

struct rule { uint8_t kind, flags, groups; /* allowed values of ModRM.reg, one bit each; 0 means all */ };
static struct rule rules[4][256];

static void allow(int map, int first, int last, int kind, int flags)
{
    for (int op = first; op <= last; op++) rules[map][op] = (struct rule){(uint8_t)kind, (uint8_t)flags, 0};
}

static void group(int map, int op, int kind, unsigned groups)
{
    rules[map][op] = (struct rule){(uint8_t)kind, M, (uint8_t)groups};
}

static void make_rules(void)
{
    /* one-byte map: the arithmetic block, six forms for each of eight operations */
    for (int base = 0; base < 0x40; base += 8) {
        allow(0, base, base + 3, PL, M);
        allow(0, base + 4, base + 5, PL, 0);
    }
    allow(0, 0x50, 0x57, PUSH, 0);
    allow(0, 0x58, 0x5F, POP, 0);
    allow(0, 0x63, 0x63, PL, M);
    allow(0, 0x68, 0x68, PUSH, 0);
    allow(0, 0x69, 0x69, PL, M);
    allow(0, 0x6A, 0x6A, PUSH, 0);
    allow(0, 0x6B, 0x6B, PL, M);
    allow(0, 0x70, 0x7F, PL, 0);
    allow(0, 0x80, 0x81, PL, M);
    allow(0, 0x83, 0x8B, PL, M);
    allow(0, 0x8D, 0x8D, PL, M);
    group(0, 0x8F, POPRM, 0x01);
    allow(0, 0x90, 0x99, PL, 0);
    allow(0, 0x9C, 0x9C, PUSH, 0);
    allow(0, 0x9D, 0x9D, POPF, 0);
    allow(0, 0x9E, 0x9F, PL, 0);
    allow(0, 0xA0, 0xA3, MOFFS, 0);
    allow(0, 0xA4, 0xA7, STR_SD, 0);
    allow(0, 0xA8, 0xA9, PL, 0);
    allow(0, 0xAA, 0xAB, STR_D, 0);
    allow(0, 0xAC, 0xAD, STR_S, 0);
    allow(0, 0xAE, 0xAF, STR_D, 0);
    allow(0, 0xB0, 0xBF, PL, 0);
    allow(0, 0xC0, 0xC1, PL, M);
    allow(0, 0xC2, 0xC3, POP, 0);
    group(0, 0xC6, PL, 0x01);
    group(0, 0xC7, PL, 0x01);
    allow(0, 0xC8, 0xC8, ENTER, 0);
    allow(0, 0xC9, 0xC9, LEAVE, 0);
    allow(0, 0xCC, 0xCC, PL, 0);
    allow(0, 0xD0, 0xD3, PL, M);
    allow(0, 0xD7, 0xD7, XLAT, 0);
    allow(0, 0xE0, 0xE3, PL, 0);
    allow(0, 0xE8, 0xE8, PUSH, 0);
    allow(0, 0xE9, 0xE9, PL, 0);
    allow(0, 0xEB, 0xEB, PL, 0);
    allow(0, 0xF5, 0xF5, PL, 0);
    allow(0, 0xF6, 0xF7, PL, M);
    allow(0, 0xF8, 0xF9, PL, 0);
    allow(0, 0xFC, 0xFD, PL, 0);
    group(0, 0xFE, PL, 0x03);
    group(0, 0xFF, PUSHRM, 0x57);  /* inc dec call jmp push; never the far forms */

    /* 0F */
    allow(1, 0x0B, 0x0B, PL, 0);
    allow(1, 0x0D, 0x0D, PL, M);
    allow(1, 0x10, 0x1F, PL, M);
    allow(1, 0x28, 0x2F, PL, M);
    allow(1, 0x40, 0x76, PL, M);
    allow(1, 0x77, 0x77, PL, 0);   /* emms, vzeroupper */
    allow(1, 0x7C, 0x7F, PL, M);
    allow(1, 0x80, 0x8F, PL, 0);
    allow(1, 0x90, 0x9F, PL, M);
    allow(1, 0xA3, 0xA3, BITS, M);
    allow(1, 0xA4, 0xA5, PL, M);
    allow(1, 0xAB, 0xAB, BITS, M);
    allow(1, 0xAC, 0xAD, PL, M);
    group(1, 0xAE, PL, 0xE0);      /* the fences; restricted to the register form below */
    allow(1, 0xAF, 0xB1, PL, M);
    allow(1, 0xB3, 0xB3, BITS, M);
    allow(1, 0xB6, 0xB8, PL, M);
    group(1, 0xBA, PL, 0xF0);
    allow(1, 0xBB, 0xBB, BITS, M);
    allow(1, 0xBC, 0xC6, PL, M);
    group(1, 0xC7, PL, 0x02);      /* cmpxchg8b, cmpxchg16b */
    allow(1, 0xC8, 0xCF, PL, 0);
    allow(1, 0xD0, 0xF6, PL, M);
    allow(1, 0xF7, 0xF7, MASKMOV, M);
    allow(1, 0xF8, 0xFE, PL, M);

    /* 0F 38 */
    allow(2, 0x00, 0x0F, PL, M);
    allow(2, 0x10, 0x25, PL, M);
    allow(2, 0x28, 0x2B, PL, M);
    allow(2, 0x30, 0x41, PL, M);
    allow(2, 0x45, 0x47, PL, M);
    allow(2, 0x58, 0x5A, PL, M);
    allow(2, 0x78, 0x79, PL, M);
    allow(2, 0x96, 0xBF, PL, M);   /* fused multiply-add */
    allow(2, 0xDB, 0xDF, PL, M);
    allow(2, 0xF0, 0xF3, PL, M);
    allow(2, 0xF5, 0xF7, PL, M);

    /* 0F 3A */
    allow(3, 0x00, 0x0F, PL, M);
    allow(3, 0x14, 0x19, PL, M);
    allow(3, 0x20, 0x22, PL, M);
    allow(3, 0x38, 0x39, PL, M);
    allow(3, 0x40, 0x42, PL, M);
    allow(3, 0x44, 0x44, PL, M);
    allow(3, 0x46, 0x46, PL, M);
    allow(3, 0x4A, 0x4C, PL, M);
    allow(3, 0x60, 0x63, PL, M);
    allow(3, 0xDF, 0xDF, PL, M);
    allow(3, 0xF0, 0xF0, PL, M);
}

/* ---- cases ---- */

struct test {
    uint32_t form, seed;
    const uint8_t *code;
    unsigned len, window, opts, flags;
    const uint8_t *parts;       /* of a sequence: the length of each instruction in the low 7 bits */
    unsigned count;
    uint64_t regs[16];
    uint8_t zmm[16][64];
};

static const uint8_t *input, *input_end, *cursor;
static uint8_t out[1 << 23];
static size_t out_len;
static uint8_t background[WINDOW_SIZE], image[WINDOW_SIZE];
static struct test now;
static unsigned steps;
static unsigned ymm_at = 576, zmm_at = 1152;
static uint64_t main_fs;
static int phase;
static greg_t main_gregs[NGREG];
static uint8_t main_fp[8192];
static size_t main_fp_size;

static uint64_t splitmix(uint64_t *s)
{
    uint64_t z = (*s += 0x9E3779B97F4A7C15ull);
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBull;
    return z ^ (z >> 31);
}

static uint64_t window_of(unsigned which)
{
    return which == 2 ? WINDOW_READONLY : which ? WINDOW_LOW : WINDOW_HIGH;
}

static uint8_t *readonly_behind;    /* the pages of the read-only window, where this program can write them */

static void flush(void)
{
    size_t at = 0;
    while (at < out_len) {
        ssize_t n = syscall(SYS_write, 1, out + at, out_len - at);
        if (n <= 0) syscall(SYS_exit_group, 3);
        at += (size_t)n;
    }
    out_len = 0;
}

static void put(const void *p, size_t n) { memcpy(out + out_len, p, n); out_len += n; }
static void put8(uint8_t v) { put(&v, 1); }
static void put16(uint16_t v) { put(&v, 2); }
static void put64(uint64_t v) { put(&v, 8); }

/* Reads the next case, or returns 0 at the end of the input. A damaged input ends the program. */
static int next_case(void)
{
    if (cursor == input_end) return 0;
    const uint8_t *p = cursor;
    uint16_t size;
    if (input_end - p < 2) syscall(SYS_exit_group, 4);
    memcpy(&size, p, 2);
    p += 2;
    if ((size_t)(input_end - p) < size) syscall(SYS_exit_group, 4);
    cursor = p + size;
    memcpy(&now.form, p, 4); p += 4;
    now.len = *p++;
    now.code = p; p += now.len;
    now.window = *p++;
    now.opts = *p++;
    memcpy(&now.seed, p, 4); p += 4;
    now.flags = *p++;

    uint64_t s = now.seed;
    for (int i = 0; i < 16; i++) now.regs[i] = splitmix(&s);
    for (int i = 0; i < 16; i++)
        for (int k = 0; k < 8; k++) {
            uint64_t v = splitmix(&s);
            memcpy(now.zmm[i] + 8 * k, &v, 8);
        }
    now.regs[4] = window_of(now.window) + STACK_START;

    for (unsigned n = *p++; n; n--) {
        unsigned reg = *p++ & 15;
        memcpy(&now.regs[reg], p, 8); p += 8;
    }
    for (unsigned n = *p++; n; n--) {
        unsigned reg = *p++ & 15;
        memcpy(now.zmm[reg], p, 16); p += 16;
    }
    memcpy(image, background, WINDOW_SIZE);
    for (unsigned n = *p++; n; n--) {
        uint16_t off;
        memcpy(&off, p, 2); p += 2;
        unsigned len = *p++;
        if (off + len <= WINDOW_SIZE) memcpy(image + off, p, len);
        p += len;
    }
    now.count = 0;
    if (now.opts & OPT_SEQ) {
        now.count = *p++;
        now.parts = p;
    }
    return 1;
}

/* ---- the safety check ---- */

/* Whether n bytes from a are harmless: in the window or the unmapped room around it, or never writable at all. */
static int safe(uint64_t a, uint64_t n)
{
    uint64_t w = window_of(now.window);
    if (a >= w - GUARD && a + n <= w + WINDOW_SIZE + GUARD && a + n >= a) return 1;
    if (a <= GUARD - n) return 1;          /* below the lowest address anything can be mapped at */
    return a >= (1ull << 47);              /* not canonical, or the kernel's half */
}

/* 0 if the instruction of len bytes at c, which lies at address at, may run from the state in now; else why not. */
static int check(const uint8_t *c, unsigned len, uint64_t at)
{
    unsigned i = 0;
    int p66 = 0, p67 = 0, rep = 0, seg = 0, rex = 0, map = 0, vex = 0, w = 0, r = 0, x = 0, b = 0;
    if (len == 0 || len > 15) return 1;
    for (; i < len; i++) {
        uint8_t v = c[i];
        if (v == 0x66) p66 = 1, rex = 0;
        else if (v == 0x67) p67 = 1, rex = 0;
        else if (v == 0xF2 || v == 0xF3) rep = 1, rex = 0;
        else if (v == 0x64 || v == 0x65) seg = v, rex = 0;
        else if (v == 0xF0 || v == 0x2E || v == 0x36 || v == 0x3E || v == 0x26) rex = 0;
        else if (v >= 0x40 && v <= 0x4F) rex = v;
        else break;
    }
    if (i >= len) return 1;
    w = rex >> 3 & 1; r = rex >> 2 & 1; x = rex >> 1 & 1; b = rex & 1;
    if (c[i] == 0xC5) {
        if (i + 2 >= len) return 1;
        vex = 1; map = 1; r = !(c[i + 1] & 0x80);
        i += 2;
    } else if (c[i] == 0xC4) {
        if (i + 3 >= len) return 1;
        vex = 1; map = c[i + 1] & 0x1F;
        r = !(c[i + 1] & 0x80); x = !(c[i + 1] & 0x40); b = !(c[i + 1] & 0x20); w = c[i + 2] >> 7;
        if (map < 1 || map > 3) return 2;
        i += 3;
    } else if (c[i] == 0x0F) {
        map = 1;
        if (++i >= len) return 1;
        if (c[i] == 0x38) map = 2, i++;
        else if (c[i] == 0x3A) map = 3, i++;
    }
    if (i >= len) return 1;
    unsigned op = c[i++];
    struct rule rule = rules[map][op];
    if (rule.kind == NO) return 2;
    if (vex && map == 0) return 2;

    uint64_t fs = (now.opts & OPT_FS) ? window_of(now.window) : 0;
    uint64_t gs = (now.opts & OPT_GS) ? window_of(now.window) : 0;
    /* A segment base that the case does not set is the harness's own: never reach through it. */
    if (seg == 0x64 && !(now.opts & OPT_FS)) return 3;
    if (seg == 0x65 && !(now.opts & OPT_GS)) return 3;
    uint64_t base_of_segment = seg == 0x64 ? fs : seg == 0x65 ? gs : 0;

    int has_modrm = rule.flags & M;
    int kind = rule.kind;
    unsigned reg = 0, mod = 3, rm = 0;
    int memory = 0, base_is_sp = 0;
    uint64_t ea = 0;
    if (has_modrm) {
        if (i >= len) return 1;
        uint8_t m = c[i++];
        mod = m >> 6; reg = (m >> 3 & 7); rm = m & 7;
        if (rule.groups && !(rule.groups & (1u << reg))) return 2;
        if (map == 1 && op == 0xAE && mod != 3) return 2;
        if (map == 0 && op == 0xFF && reg != 6) kind = reg == 2 ? PUSH : PL;  /* call pushes, inc dec jmp do not */
        if (mod != 3) {
            memory = 1;
            uint64_t base = 0, index = 0;
            int disp_size = mod == 1 ? 1 : mod == 2 ? 4 : 0;
            if (rm == 4) {
                if (i >= len) return 1;
                uint8_t sib = c[i++];
                unsigned ix = (sib >> 3 & 7) | x << 3, bs = (sib & 7) | b << 3;
                if (ix != 4) index = now.regs[ix] << (sib >> 6);
                if ((sib & 7) == 5 && mod == 0) disp_size = 4;
                else base = now.regs[bs], base_is_sp = bs == 4;
            } else if (mod == 0 && rm == 5) {
                disp_size = 4;
                base = at + len;
            } else {
                base = now.regs[rm | b << 3];
                base_is_sp = (rm | b << 3) == 4;
            }
            int64_t disp = 0;
            if (i + disp_size > len) return 1;
            if (disp_size == 1) disp = (int8_t)c[i];
            else if (disp_size == 4) { int32_t d; memcpy(&d, c + i, 4); disp = d; }
            ea = base + index + (uint64_t)disp;
            if (p67) ea &= 0xFFFFFFFFull;
            ea += base_of_segment;
        }
    }

    unsigned full_reg = reg | r << 3;
    if (kind == BITS && memory) {
        int width = w ? 64 : p66 ? 16 : 32;
        int64_t off = (int64_t)(now.regs[full_reg] << (64 - width)) >> (64 - width);
        ea += (uint64_t)((off >> (w ? 6 : p66 ? 4 : 5)) * (width / 8));
        if (!safe(ea, 8)) return 3;
    }
    /* lea and the multi-byte nop form an address and touch nothing. */
    int touches = !(map == 0 && op == 0x8D) && !(map == 1 && (op == 0x0D || (op >= 0x18 && op <= 0x1F)));
    if (memory && touches && kind != BITS) {
        if (!safe(ea, 64)) return 3;
        if ((kind == POPRM) && base_is_sp && !safe(ea + 8, 64)) return 3;
    }

    uint64_t rsp = now.regs[4];
    switch (kind) {
    case PUSH:
    case PUSHRM:
        if (!safe(rsp - 16, 24)) return 3;
        break;
    case POP:
    case POPRM:
        if (!safe(rsp, 8)) return 3;
        break;
    case LEAVE:
        if (!safe(now.regs[5], 8)) return 3;
        break;
    case ENTER:
        if (i + 3 > len || c[i + 2] != 0) return 2;  /* no nesting levels */
        if (!safe(rsp - 16, 24)) return 3;
        break;
    case POPF: {
        if (now.opts & OPT_SEQ) return 2;   /* the window is no longer what the case says it is */
        if (!safe(rsp, 8)) return 3;
        uint64_t in = rsp - window_of(now.window);
        if (in <= WINDOW_SIZE - 8) {
            uint64_t v;
            memcpy(&v, image + in, 8);
            /* alignment check, nested task and I/O level would change how the harness itself runs */
            if (v & ((1u << 18) | (1u << 14) | (3u << 12))) return 3;
        } else if (in < WINDOW_SIZE || in > (uint64_t)-8) return 3;
        break;
    }
    case STR_SD:
    case STR_S:
    case STR_D: {
        uint64_t count = 1, size = (op & 1) ? (w ? 8 : p66 ? 2 : 4) : 1;
        if (rep) count = p67 ? (uint32_t)now.regs[1] : now.regs[1];
        if (count > REP_MAX) return 3;
        uint64_t span = (count ? count - 1 : 0) * size;
        uint64_t si = p67 ? (uint32_t)now.regs[6] : now.regs[6];
        uint64_t di = p67 ? (uint32_t)now.regs[7] : now.regs[7];
        si += base_of_segment;
        uint64_t down = (now.flags & 0x20) ? span : 0;
        if (kind != STR_D && !safe(si - down, span + 8)) return 3;
        if (kind != STR_S && !safe(di - down, span + 8)) return 3;
        break;
    }
    case MOFFS: {
        uint64_t a = 0;
        unsigned n = p67 ? 4 : 8;
        if (i + n > len) return 1;
        memcpy(&a, c + i, n);
        if (!safe(a + base_of_segment, 8)) return 3;
        break;
    }
    case XLAT: {
        uint64_t a = now.regs[3] + (uint8_t)now.regs[0];
        if (p67) a = (uint32_t)a;
        if (!safe(a + base_of_segment, 8)) return 3;
        break;
    }
    case MASKMOV:
        if (!safe(now.regs[7], 32)) return 3;
        break;
    default:
        break;
    }
    return 0;
}

/* ---- the machine state ---- */

static const int greg_of[16] = {
    REG_RAX, REG_RCX, REG_RDX, REG_RBX, REG_RSP, REG_RBP, REG_RSI, REG_RDI,
    REG_R8, REG_R9, REG_R10, REG_R11, REG_R12, REG_R13, REG_R14, REG_R15,
};
static const unsigned flag_bit[7] = {0, 2, 4, 6, 7, 10, 11};  /* cf pf af zf sf df of */

static void load(ucontext_t *uc)
{
    greg_t *g = uc->uc_mcontext.gregs;
    uint8_t *fp = (uint8_t *)uc->uc_mcontext.fpregs;
    for (int i = 0; i < 16; i++) g[greg_of[i]] = (greg_t)now.regs[i];
    uint64_t efl = 0x202 | 0x100;  /* interrupts on, trap after one instruction */
    for (int i = 0; i < 7; i++)
        if (now.flags >> i & 1) efl |= 1ull << flag_bit[i];
    g[REG_EFL] = (greg_t)efl;
    g[REG_RIP] = (greg_t)CODE_AT;

    uint16_t cw = 0x37F;
    uint32_t mxcsr = 0x1F80;
    memcpy(fp, &cw, 2);
    memset(fp + 2, 0, 4);
    memcpy(fp + 24, &mxcsr, 4);
    for (int i = 0; i < 16; i++) {
        memcpy(fp + 160 + 16 * i, now.zmm[i], 16);
        memcpy(fp + ymm_at + 16 * i, now.zmm[i] + 16, 16);
        memcpy(fp + zmm_at + 32 * i, now.zmm[i] + 32, 32);
    }
    uint64_t present;
    memcpy(&present, fp + 512, 8);
    present |= 1 | 2 | 4 | 0x40;
    memcpy(fp + 512, &present, 8);

    memset((void *)CODE_AT, 0xCC, 272);
    memcpy((void *)CODE_AT, now.code, now.len);
    memcpy(now.window == 2 ? readonly_behind : (uint8_t *)window_of(now.window), image, WINDOW_SIZE);
}

static void record(int status, uint64_t rip, uint64_t fault, const ucontext_t *uc)
{
    size_t start = out_len;
    uint32_t size = 0;
    put(&size, 4);
    put8((uint8_t)status);
    put64(rip);
    put64(fault);
    uint64_t regs[16];
    unsigned flags = 0;
    if (uc) {
        const greg_t *g = uc->uc_mcontext.gregs;
        for (int i = 0; i < 16; i++) regs[i] = (uint64_t)g[greg_of[i]];
        for (int i = 0; i < 7; i++)
            if ((uint64_t)g[REG_EFL] >> flag_bit[i] & 1) flags |= 1u << i;
    } else {
        memcpy(regs, now.regs, sizeof regs);
        flags = now.flags;
    }
    put(regs, sizeof regs);
    put8((uint8_t)flags);

    uint8_t after[16][64];
    memset(after, 0, sizeof after);
    if (uc) {
        const uint8_t *fp = (const uint8_t *)uc->uc_mcontext.fpregs;
        uint64_t present;
        memcpy(&present, fp + 512, 8);
        for (int i = 0; i < 16; i++) {
            if (present & 2) memcpy(after[i], fp + 160 + 16 * i, 16);
            if (present & 4) memcpy(after[i] + 16, fp + ymm_at + 16 * i, 16);
            if (present & 0x40) memcpy(after[i] + 32, fp + zmm_at + 32 * i, 32);
        }
    } else {
        memcpy(after, now.zmm, sizeof after);
    }
    uint16_t changed = 0;
    for (int i = 0; i < 16; i++)
        if (memcmp(after[i], now.zmm[i], 64)) changed |= (uint16_t)(1u << i);
    put16(changed);
    for (int i = 0; i < 16; i++)
        if (changed >> i & 1) put(after[i], 64);

    size_t count_at = out_len;
    uint16_t count = 0;
    put16(0);
    if (uc) {
        const uint8_t *window = (const uint8_t *)window_of(now.window);
        for (unsigned at = 0; at < WINDOW_SIZE; at += 8) {
            uint64_t a, b;
            memcpy(&a, window + at, 8);
            memcpy(&b, image + at, 8);
            if (a == b) continue;
            for (unsigned k = 0; k < 8; k++)
                if (window[at + k] != image[at + k]) {
                    put16((uint16_t)(at + k));
                    put8(window[at + k]);
                    count++;
                }
        }
    }
    memcpy(out + count_at, &count, 2);
    size = (uint32_t)(out_len - start - 4);
    memcpy(out + start, &size, 4);
    if (out_len > sizeof out - (1 << 16)) flush();
}

/* The check for the instruction of a sequence that starts at this address, from these registers. Why not, or 0. */
static int check_part(uint64_t rip, const uint64_t regs[16], unsigned flags)
{
    unsigned offset = 0;
    for (unsigned k = 0; k < now.count; k++) {
        unsigned length = now.parts[k] & 0x7F;
        if (CODE_AT + offset == rip) {
            if (offset + length > now.len) return 1;
            uint64_t kept[16];
            unsigned kept_flags = now.flags;
            memcpy(kept, now.regs, sizeof kept);
            memcpy(now.regs, regs, sizeof kept);
            now.flags = flags;
            int why = check(now.code + offset, length, rip);
            memcpy(now.regs, kept, sizeof kept);
            now.flags = kept_flags;
            return why;
        }
        offset += length;
    }
    return 5;                   /* into the middle of an instruction */
}

/* Loads the next runnable case into the context. Returns 0 when there is none left. */
static int start_next(ucontext_t *uc)
{
    while (next_case()) {
        int why = (now.opts & OPT_SEQ) ? check_part(CODE_AT, now.regs, now.flags)
                                       : check(now.code, now.len, CODE_AT);
        if (why) {
            record(ST_REFUSED, 0, (uint64_t)why, NULL);
            continue;
        }
        steps = 0;
        load(uc);
        if (now.opts & OPT_GS) _writegsbase_u64(window_of(now.window));
        if (now.opts & OPT_FS) _writefsbase_u64(window_of(now.window));
        return 1;
    }
    return 0;
}

static void on_signal(int sig, siginfo_t *info, void *context)
{
    _writefsbase_u64(main_fs);  /* first: a case may have moved it */
    ucontext_t *uc = context;
    uint8_t *fp = (uint8_t *)uc->uc_mcontext.fpregs;
    if (phase == 0) {
        uint32_t magic, size;
        memcpy(&magic, fp + 464, 4);
        memcpy(&size, fp + 464 + 4, 4);  /* extended_size: the whole signal frame's state */
        if (sig != SIGTRAP || magic != 0x46505853u || size > sizeof main_fp) syscall(SYS_exit_group, 5);
        memcpy(main_gregs, uc->uc_mcontext.gregs, sizeof main_gregs);
        main_fp_size = size;
        memcpy(main_fp, fp, size);
        phase = 1;
    } else {
        int status;
        uint64_t rip = (uint64_t)uc->uc_mcontext.gregs[REG_RIP];
        uint64_t fault = 0;
        if (sig == SIGTRAP) status = info->si_code == TRAP_TRACE ? ST_DONE : ST_BREAK;
        else {
            status = sig == SIGSEGV ? ST_SEGV : sig == SIGFPE ? ST_FPE : sig == SIGILL ? ST_ILL : ST_BUS;
            if (sig == SIGSEGV || sig == SIGBUS) fault = (uint64_t)info->si_addr;
        }
        if (status == ST_DONE && (now.opts & OPT_REP) && rip == CODE_AT) {
            if (++steps <= REP_MAX + 1) {
                if (now.opts & OPT_GS) _writegsbase_u64(window_of(now.window));
                if (now.opts & OPT_FS) _writefsbase_u64(window_of(now.window));
                return;
            }
            status = ST_STEPS;
        }
        if (status == ST_DONE && (now.opts & OPT_SEQ) && rip >= CODE_AT && rip < CODE_AT + now.len) {
            const greg_t *g = uc->uc_mcontext.gregs;
            uint64_t regs[16];
            unsigned flags = 0;
            for (int i = 0; i < 16; i++) regs[i] = (uint64_t)g[greg_of[i]];
            for (int i = 0; i < 7; i++)
                if ((uint64_t)g[REG_EFL] >> flag_bit[i] & 1) flags |= 1u << i;
            int why = ++steps > SEQ_MAX ? 0 : check_part(rip, regs, flags);
            if (steps > SEQ_MAX) status = ST_STEPS;
            else if (why) status = ST_REFUSED, fault = (uint64_t)why;
            else {
                if (now.opts & OPT_GS) _writegsbase_u64(window_of(now.window));
                if (now.opts & OPT_FS) _writefsbase_u64(window_of(now.window));
                return;
            }
        }
        record(status, rip, fault, uc);
    }
    if (!start_next(uc)) {
        memcpy(uc->uc_mcontext.gregs, main_gregs, sizeof main_gregs);
        memcpy(fp, main_fp, main_fp_size);
        phase = 2;
    }
}

/* ---- setup ---- */

static void must(int ok, const char *what)
{
    if (ok) return;
    syscall(SYS_write, 2, "nrun: ", 6);
    syscall(SYS_write, 2, what, strlen(what));
    syscall(SYS_write, 2, " failed\n", 8);
    _exit(2);
}

static void map_at(uint64_t at, size_t size, int prot)
{
    void *got = mmap((void *)at, size, prot, MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED_NOREPLACE, -1, 0);
    must(got == (void *)at, "mmap at a fixed address");
}

/* A third window that a case cannot write: the same pages are mapped twice, and only the other view, which lies
 * nowhere near what an instruction is allowed to reach, is writable. */
static void map_readonly_window(void)
{
    int fd = (int)syscall(SYS_memfd_create, "window", 0);
    must(fd >= 0 && ftruncate(fd, WINDOW_SIZE) == 0, "memory for the read-only window");
    map_at(WINDOW_READONLY - GUARD, GUARD, PROT_NONE);
    void *view = mmap((void *)WINDOW_READONLY, WINDOW_SIZE, PROT_READ, MAP_SHARED | MAP_FIXED_NOREPLACE, fd, 0);
    must(view == (void *)WINDOW_READONLY, "the read-only view");
    map_at(WINDOW_READONLY + WINDOW_SIZE, GUARD, PROT_NONE);
    readonly_behind = mmap(NULL, WINDOW_SIZE, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    must(readonly_behind != MAP_FAILED, "the writable view");
    close(fd);
}

static void sandbox(void)
{
    struct sock_filter filter[] = {
        BPF_STMT(BPF_LD | BPF_W | BPF_ABS, offsetof(struct seccomp_data, arch)),
        BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, AUDIT_ARCH_X86_64, 1, 0),
        BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_KILL_PROCESS),
        /* no system call from the code page */
        BPF_STMT(BPF_LD | BPF_W | BPF_ABS, offsetof(struct seccomp_data, instruction_pointer) + 4),
        BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, (uint32_t)(CODE_AT >> 32), 0, 1),
        BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_KILL_PROCESS),
        BPF_STMT(BPF_LD | BPF_W | BPF_ABS, offsetof(struct seccomp_data, nr)),
        BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, SYS_write, 4, 0),
        BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, SYS_exit_group, 3, 0),
        BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, SYS_exit, 2, 0),
        BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, SYS_rt_sigreturn, 1, 0),
        BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_KILL_PROCESS),
        BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_ALLOW),
    };
    struct sock_fprog program = {sizeof filter / sizeof filter[0], filter};
    must(prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) == 0, "no_new_privs");
    must(prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, &program) == 0, "seccomp");
}

int main(void)
{
    static uint8_t signal_stack[1 << 17] __attribute__((aligned(64)));
    make_rules();

    struct stat st;
    must(fstat(0, &st) == 0 && S_ISREG(st.st_mode), "standard input as a file");
    if (st.st_size == 0) return 0;
    input = mmap(NULL, (size_t)st.st_size, PROT_READ, MAP_PRIVATE | MAP_POPULATE, 0, 0);
    must(input != MAP_FAILED, "mapping the cases");
    cursor = input;
    input_end = input + st.st_size;

    map_at(CODE_AT, 4096, PROT_READ | PROT_WRITE | PROT_EXEC);
    for (unsigned k = 0; k < 2; k++) {
        map_at(window_of(k) - GUARD, GUARD, PROT_NONE);
        map_at(window_of(k), WINDOW_SIZE, PROT_READ | PROT_WRITE);
        map_at(window_of(k) + WINDOW_SIZE, GUARD, PROT_NONE);
    }
    map_readonly_window();
    for (unsigned i = 0; i < WINDOW_SIZE / 8; i++) {
        uint64_t s = i, v = splitmix(&s);
        memcpy(background + 8 * i, &v, 8);
    }

    unsigned a, b, c, d;
    __cpuid_count(7, 0, a, b, c, d);
    __cpuid_count(1, 0, a, b, c, d);
    must((c >> 27 & 1) != 0, "xsave support");
    __cpuid_count(0xD, 2, a, b, c, d);
    ymm_at = b;
    __cpuid_count(0xD, 6, a, b, c, d);
    zmm_at = b;
    must(zmm_at != 0, "AVX-512 state (run on a processor that has it)");

    stack_t stack = {.ss_sp = signal_stack, .ss_size = sizeof signal_stack};
    must(sigaltstack(&stack, NULL) == 0, "sigaltstack");
    struct sigaction action = {0};
    action.sa_sigaction = on_signal;
    action.sa_flags = SA_SIGINFO | SA_ONSTACK;
    sigfillset(&action.sa_mask);
    const int signals[] = {SIGTRAP, SIGSEGV, SIGFPE, SIGILL, SIGBUS};
    for (unsigned i = 0; i < 5; i++) must(sigaction(signals[i], &action, NULL) == 0, "sigaction");

    struct rlimit cpu = {600, 600}, core_file = {0, 0};
    setrlimit(RLIMIT_CPU, &cpu);
    setrlimit(RLIMIT_CORE, &core_file);
    main_fs = _readfsbase_u64();
    sandbox();

    __asm__ volatile("int3" ::: "memory");  /* enters the handler, which runs every case and then comes back */
    flush();
    _exit(phase == 2 ? 0 : 6);
}
