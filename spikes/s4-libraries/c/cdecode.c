/* The plain C program the Blood one is compared with, and a hostile-input driver.
 *   cdecode bench PASSES ADDRESS FILE   FILE holds raw code bytes
 *   cdecode hostile SEED ROUNDS         every input in a buffer of exactly its size
 */
#define _POSIX_C_SOURCE 200809L
#include "zx.h"
#include <Zydis/Zydis.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#define BATCH 4096

static uint64_t now(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000000000u + (uint64_t)t.tv_nsec;
}

struct result { uint64_t n, failed, sum; };

static struct result single(const uint8_t *code, size_t len, uint64_t address)
{
    struct result r = {0, 0, 0};
    zx_insn insn;
    for (size_t at = 0; at < len; r.n++) {
        uint32_t status = zx_decode(64, code + at, len - at, address + at, &insn);
        at += status == ZX_OK ? insn.length : 1;
        r.failed += status != ZX_OK;
        r.sum = r.sum * 31 + insn.length + insn.op + (uint64_t)insn.operands[0].value;
    }
    return r;
}

static struct result batch(const uint8_t *code, size_t len, uint64_t address, zx_insn *out)
{
    struct result r = {0, 0, 0};
    for (size_t at = 0; at < len;) {
        uint64_t consumed = 0;
        size_t got = zx_decode_batch(64, code + at, len - at, address + at, out, BATCH, &consumed);
        for (size_t i = 0; i < got; i++) {
            r.failed += out[i].status != ZX_OK;
            r.sum = r.sum * 31 + out[i].length + out[i].op + (uint64_t)out[i].operands[0].value;
        }
        r.n += got;
        at += consumed;
    }
    return r;
}

/* The library alone, with no conversion into our record. */
static uint64_t raw(const uint8_t *code, size_t len)
{
    ZydisDecoder decoder;
    ZydisDecodedInstruction insn;
    ZydisDecodedOperand operands[ZYDIS_MAX_OPERAND_COUNT];
    uint64_t sum = 0;
    ZydisDecoderInit(&decoder, ZYDIS_MACHINE_MODE_LONG_64, ZYDIS_STACK_WIDTH_64);
    for (size_t at = 0; at < len;) {
        if (ZYAN_SUCCESS(ZydisDecoderDecodeFull(&decoder, code + at, len - at, &insn, operands))) {
            sum += insn.length + insn.mnemonic;
            at += insn.length;
        } else {
            at += 1;
        }
    }
    return sum;
}

static int bench(int passes, uint64_t address, const char *path)
{
    FILE *f = fopen(path, "rb");
    if (!f || fseek(f, 0, SEEK_END)) return 2;
    long size = ftell(f);
    rewind(f);
    uint8_t *code = malloc((size_t)size);
    zx_insn *out = malloc(BATCH * sizeof *out);
    if (size <= 0 || !code || !out || fread(code, 1, (size_t)size, f) != (size_t)size) return 2;
    fclose(f);
    struct result s = {0, 0, 0}, b = {0, 0, 0};
    uint64_t best_single = UINT64_MAX, best_batch = UINT64_MAX, best_raw = UINT64_MAX, keep = 0;
    for (int k = 0; k < passes; k++) {
        uint64_t t0 = now();
        s = single(code, (size_t)size, address);
        uint64_t t1 = now();
        b = batch(code, (size_t)size, address, out);
        uint64_t t2 = now();
        keep += raw(code, (size_t)size);
        uint64_t t3 = now();
        if (t1 - t0 < best_single) best_single = t1 - t0;
        if (t2 - t1 < best_batch) best_batch = t2 - t1;
        if (t3 - t2 < best_raw) best_raw = t3 - t2;
    }
    int same = s.n == b.n && s.sum == b.sum && s.failed == b.failed && keep != 0;
    printf("code %s bytes=%ld insns=%" PRIu64 " undecodable=%" PRIu64 " sum=%" PRIu64
           " single_ns=%" PRIu64 " batch_ns=%" PRIu64 " raw_ns=%" PRIu64 " same=%d\n",
           path, size, s.n, s.failed, s.sum, best_single, best_batch, best_raw, same);
    free(code);
    free(out);
    return !same;
}

static uint64_t next(uint64_t *s)
{
    *s ^= *s << 13;
    *s ^= *s >> 7;
    *s ^= *s << 17;
    return *s;
}

/* Returns the number of broken promises. The sanitizer watches the buffer's edges. */
static int probe(uint32_t mode, const uint8_t *bytes, size_t len)
{
    int bad = 0;
    zx_insn insn;
    uint8_t *exact = malloc(len ? len : 1);
    if (!exact) exit(2);
    memcpy(exact, bytes, len);
    uint32_t status = zx_decode(mode, exact, len, 0x1000, &insn);
    free(exact);
    if (status != insn.status || status > ZX_TOO_LONG) bad++;
    if (status != ZX_OK) return bad + (insn.length != 0);
    if (insn.length == 0 || insn.length > 15 || insn.length > len || insn.op == 0) return bad + 1;
    size_t length = insn.length;
    for (size_t n = 0; n < length; n++) {
        uint8_t *shorter = malloc(n ? n : 1);
        if (!shorter) exit(2);
        memcpy(shorter, bytes, n);
        if (zx_decode(mode, shorter, n, 0x1000, &insn) != ZX_TRUNCATED) bad++;
        free(shorter);
    }
    return bad;
}

static int hostile(uint64_t seed, uint64_t rounds)
{
    uint64_t state = seed | 1, bad = 0, total = 0;
    uint8_t code[64];
    for (uint64_t i = 0; i < rounds; i++, total++) {
        size_t len = next(&state) % 24;
        for (size_t k = 0; k < len; k++) code[k] = (uint8_t)(next(&state) >> 24);
        bad += (uint64_t)probe(i & 1 ? 32 : 64, code, len);
    }
    for (uint32_t start = 0; start < 65536; start++, total++) {
        code[0] = (uint8_t)(start >> 8);
        code[1] = (uint8_t)start;
        for (size_t k = 2; k < 16; k++) code[k] = (uint8_t)(next(&state) >> 24);
        bad += (uint64_t)probe(64, code, 16);
        bad += (uint64_t)probe(32, code, 16);
    }
    /* the calls a careless caller could make */
    zx_insn insn, two[2];
    uint64_t consumed = 99;
    bad += zx_decode(7, code, 16, 0, &insn) != ZX_BAD_ARGUMENT;
    bad += zx_decode_batch(7, code, 16, 0, two, 2, &consumed) != 0 || consumed != 0;
    bad += zx_decode_batch(64, code, 16, 0, two, 0, &consumed) != 0;
    uint8_t name[4];
    bad += zx_op_name(0xffffffffu, name, sizeof name) != 0;
    bad += zx_op_name(1, name, 0) != 0;
    printf("hostile: inputs=%" PRIu64 " bad=%" PRIu64 "\n", total, bad);
    return bad != 0;
}

int main(int argc, char **argv)
{
    if (argc == 5 && !strcmp(argv[1], "bench"))
        return bench(atoi(argv[2]), strtoull(argv[3], 0, 10), argv[4]);
    if (argc == 4 && !strcmp(argv[1], "hostile"))
        return hostile(strtoull(argv[2], 0, 10), strtoull(argv[3], 0, 10));
    return 2;
}
