#include "gate_rt.h"
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

#define OBJECTS 64
#define UNKNOWN 0xfefefefefefefefeULL

static struct { uintptr_t base; size_t size; } objects[OBJECTS];
static unsigned object_count;
static uint64_t state, input_hash, output_hash, *hash = &input_hash;
static int detail_on, boundary;
static uint64_t drawn[8];
static unsigned drawn_count;
uint64_t gate_calls;

/* Set only when a candidate is run, never for the original. GATE_UPPER: 1 fills the bits of an argument register
   above the parameter's width with anything (no ABI promises them); 2 leaves the low 32 as a widened value,
   which is what Clang's callees on x86-64 rely on. GATE_RETURN: the width of the candidate's declared return
   type, if it is narrower than the original's, with s or u for its signedness. */
static unsigned upper, result_bits, result_signed;
static uint64_t junk;

void gate_options(void)
{
    const char *mode = getenv("GATE_UPPER"), *result = getenv("GATE_RETURN");
    upper = mode ? (unsigned)strtoul(mode, 0, 10) : 0;
    if (result && (result[0] == 's' || result[0] == 'u')) {
        result_signed = result[0] == 's';
        result_bits = (unsigned)strtoul(result + 1, 0, 10);
    }
}

uint64_t gate_argument(uint64_t value, unsigned bits)
{
    unsigned keep = upper == 2 && bits < 32 ? 32 : bits;
    if (!upper || keep >= 64)
        return value;
    uint64_t z = (junk += 0x9E3779B97F4A7C15ULL);
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ULL;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBULL;
    z ^= z >> 31;
    uint64_t mask = (1ULL << keep) - 1;
    return (value & mask) | (z & ~mask);
}

uint64_t gate_result(uint64_t raw)
{
    if (!result_bits || result_bits >= 64)
        return raw;
    uint64_t mask = (1ULL << result_bits) - 1, value = raw & mask;
    if (result_signed && (value >> (result_bits - 1)))
        value |= ~mask;
    return value;
}

void gate_object(const void *base, size_t size)
{
    if (object_count == OBJECTS)
        _exit(97);
    objects[object_count].base = (uintptr_t)base;
    objects[object_count].size = size;
    object_count++;
}

uint64_t gate_normal(const void *p)
{
    uintptr_t at = (uintptr_t)p;
    if (at == 0)
        return 0;
    /* Inside an object first, so that the end of one object is not read as the start of the next. */
    for (unsigned i = 0; i < object_count; i++)
        if (at >= objects[i].base && at < objects[i].base + objects[i].size)
            return ((uint64_t)(i + 1) << 32) | (at - objects[i].base);
    for (unsigned i = 0; i < object_count; i++)
        if (at == objects[i].base + objects[i].size)
            return ((uint64_t)(i + 1) << 32) | objects[i].size;
    return UNKNOWN;
}

void gate_seed(uint64_t seed) { state = seed; }

uint64_t gate_rand(void)
{
    uint64_t z = (state += 0x9E3779B97F4A7C15ULL);
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ULL;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBULL;
    return z ^ (z >> 31);
}

/* One input in four is made only of values at boundaries: at and around the constants of the source and the
   edges of the integer widths, and values drawn before, so that two of them can be equal or one apart. */
static uint64_t boundary_value(uint64_t r, const uint64_t *constants, unsigned count)
{
    static const uint64_t edges[] = {0, 1, 2, ~0ULL, ~1ULL, 0x7f, 0x80, 0x81, 0xff, 0x100, 0x7fff, 0x8000, 0x8001,
                                     0xffff, 0x10000, 0x7fffffffULL, 0x80000000ULL, 0x80000001ULL, 0xffffffffULL,
                                     0x100000000ULL, 0x7fffffffffffffffULL, 0x8000000000000000ULL};
    uint64_t near = (uint64_t)((r >> 40) % 3) - 1;
    uint64_t constant = count ? constants[(r >> 8) % count] : (r >> 8) % 8;
    switch (r % 8) {
    case 0: case 1: case 2: return constant + near;
    case 3: return 0 - constant + near;
    case 4: return edges[(r >> 8) % (sizeof edges / sizeof *edges)];
    case 5: case 6: return drawn_count ? drawn[(r >> 8) % (drawn_count < 8 ? drawn_count : 8)] + ((r >> 48) % 2 ? near : 0)
                                       : near;
    default: return (r >> 8) % 18;
    }
}

/* Values that are likely to matter: edges, small numbers, the constants of the function, and anything. */
uint64_t gate_pick(unsigned bits, const uint64_t *constants, unsigned count)
{
    uint64_t mask = bits >= 64 ? ~0ULL : (1ULL << bits) - 1;
    uint64_t r = gate_rand(), value;
    /* 12 is no case of the switch below: a boundary input does not take one of them as well. */
    switch (boundary ? 12 : r % 12) {
    case 12: value = boundary_value(r, constants, count); break;
    case 0: value = 0; break;
    case 1: value = 1; break;
    case 2: value = ~0ULL; break;
    case 3: value = 1ULL << (bits - 1); break;
    case 4: value = (1ULL << (bits - 1)) - 1; break;
    case 5: case 6: value = (r >> 8) % 18; break;
    case 7: case 8:
        value = count ? constants[(r >> 8) % count] + (uint64_t)((r >> 40) % 3) - 1 : (r >> 8) % 8;
        break;
    default: value = gate_rand(); break;
    }
    drawn[drawn_count++ % 8] = value & mask;
    return value & mask;
}

static void say(const char *text, size_t length)
{
    while (length) {
        ssize_t written = write(1, text, length);
        if (written <= 0)
            _exit(98);
        text += written;
        length -= (size_t)written;
    }
}

void gate_field(const char *label, const void *data, size_t size)
{
    const unsigned char *bytes = data;
    for (size_t i = 0; i < size; i++)
        *hash = (*hash ^ bytes[i]) * 0x100000001b3ULL;
    *hash = (*hash ^ size) * 0x100000001b3ULL;
    if (!detail_on)
        return;
    char line[160];
    int n = snprintf(line, sizeof line, "D %s %s ", hash == &input_hash ? "in" : "out", label);
    say(line, (size_t)n);
    for (size_t i = 0; i < size; i++) {
        n = snprintf(line, sizeof line, "%02x", bytes[i]);
        say(line, (size_t)n);
    }
    say("\n", 1);
}

void gate_value(const char *label, uint64_t value) { gate_field(label, &value, sizeof value); }

void gate_case_begin(uint64_t index, int detail)
{
    boundary = index % 4 == 3;
    junk = index * 0xD1B54A32D192ED03ULL;
    drawn_count = 0;
    input_hash = output_hash = 0xcbf29ce484222325ULL;
    hash = &input_hash;
    detail_on = detail;
    gate_calls = 0;
}

void gate_called(void) { hash = &output_hash; }

void gate_case_end(uint64_t index)
{
    char line[96];
    int n = snprintf(line, sizeof line, "C %llu %016llx %016llx\n", (unsigned long long)index,
                     (unsigned long long)input_hash, (unsigned long long)output_hash);
    say(line, (size_t)n);
}

void gate_done(uint64_t count)
{
    char line[64];
    int n = snprintf(line, sizeof line, "E %llu\n", (unsigned long long)count);
    say(line, (size_t)n);
}
