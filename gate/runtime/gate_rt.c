#include "gate_rt.h"
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#ifdef GATE_FENCES
#include <sys/mman.h>
#endif

#define OBJECTS 64
#define UNKNOWN 0xfefefefefefefefeULL

static struct { uintptr_t base; size_t size; } objects[OBJECTS];
static unsigned object_count;
static uint64_t state, input_hash, output_hash, *hash = &input_hash;
static int detail_on, boundary, quiet;
static uint64_t drawn[8];
static unsigned drawn_count;
uint64_t gate_calls;

/* Set only when a candidate is run, never for the original. GATE_UPPER: 1 fills the bits of an argument register
   above the parameter's width with anything (no ABI promises them); 2 leaves the low 32 as a widened value,
   which is what Clang's callees on x86-64 rely on. Which one is used: see compare.py. GATE_RETURN: the width of the candidate's declared return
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

void gate_fence(const void *end)
{
#ifdef GATE_FENCES
    if ((uintptr_t)end % 4096 || mprotect((void *)(uintptr_t)end, 4096, PROT_NONE))
        _exit(96);
#else
    (void)end;
#endif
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

/* The inputs chosen beforehand, and the one that is being replayed, if any. */
static uint64_t loaded[GATE_KEPT * (GATE_TAPE + 1) + 1], changed[GATE_TAPE];
static const uint64_t *kept_words[GATE_KEPT];
static unsigned kept_length[GATE_KEPT], kept;
static uint64_t inputs;
static const uint64_t *tape;
static unsigned tape_length, tape_at;
static uint64_t *record;
static unsigned record_room, recorded;

/* What is drawn: the value of the tape if there is one for this place, else the fresh one. */
static uint64_t drawn_value(uint64_t fresh)
{
    uint64_t value = tape_at < tape_length ? tape[tape_at] : fresh;
    tape_at++;
    if (recorded < record_room)
        record[recorded++] = value;
    return value;
}

void gate_replay(const uint64_t *words, unsigned length)
{
    tape = words;
    tape_length = length;
    tape_at = 0;
}

void gate_record(uint64_t *into, unsigned room)
{
    record = into;
    record_room = room;
    recorded = 0;
}

unsigned gate_recorded(void) { return recorded; }

void gate_load(uint64_t count)
{
    const char *path = getenv("GATE_TAPES");
    inputs = count;
    if (!path)
        return;
    int file = open(path, O_RDONLY);
    size_t size = 0;
    for (ssize_t got; file >= 0 && (got = read(file, (char *)loaded + size, sizeof loaded - size)) > 0;)
        size += (size_t)got;
    size_t words = size / sizeof *loaded;
    if (file < 0 || !words || loaded[0] > GATE_KEPT || words < 1 + loaded[0])
        _exit(99);
    close(file);
    size_t at = 1 + (size_t)loaded[0];
    for (; kept < loaded[0]; kept++) {
        uint64_t length = loaded[1 + kept];
        if (length > GATE_TAPE || length > words - at)
            _exit(99);
        kept_words[kept] = loaded + at;
        kept_length[kept] = (unsigned)length;
        at += (size_t)length;
    }
}

uint64_t gate_mix(uint64_t z)
{
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ULL;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBULL;
    return z ^ (z >> 31);
}

uint64_t gate_next(uint64_t *from) { return gate_mix(*from += 0x9E3779B97F4A7C15ULL); }

/* Half of them small or at the edge of a width: with numbers from all of 64 bits alone, what code compares with a
   small number would nearly always come out the same way. */
uint64_t gate_other(uint64_t *from)
{
    static const uint64_t edges[] = {0x7f, 0x80, 0xff, 0x7fff, 0x8000, 0xffff, 100, 0x7fffffff, 0x80000000u,
                                     0x7fffffffffffffffULL, 0x8000000000000000ULL};
    uint64_t r = gate_next(from);
    switch (r % 8) {
    case 0: case 1: return (r >> 8) % 18;
    case 2: return 0 - (r >> 8) % 5;
    case 3: return edges[(r >> 8) % (sizeof edges / sizeof *edges)];
    default: return gate_next(from);
    }
}

/* Change one to three values. What is drawn last are the parameters, and there are few of them among all the
   globals and elements: half the changes are made near the end. */
void gate_change(uint64_t *words, unsigned length, uint64_t *from)
{
    static const uint64_t singled_out[] = {0, 1, 2, ~0ULL, 0x80, 0x7f, 0x8000, 0x7fff, 0x80000000u, 0x7fffffff,
                                           0x8000000000000000ULL, 0x7fffffffffffffffULL};
    if (!length)
        return;
    for (unsigned n = 1 + gate_next(from) % 3; n; n--) {
        unsigned near = length < 24 ? length : 24;
        unsigned at = gate_next(from) % 2 ? length - 1 - (unsigned)(gate_next(from) % near) : (unsigned)(gate_next(from) % length);
        switch (gate_next(from) % 4) {
        case 0: words[at] += gate_next(from) % 2 ? 1 : ~0ULL; break;
        case 1: words[at] = singled_out[gate_next(from) % (sizeof singled_out / sizeof *singled_out)]; break;
        case 2: words[at] = words[gate_next(from) % length]; break;
        default: words[at] = gate_next(from); break;
        }
    }
}

static uint64_t input_number;

/* The same for the original and for a candidate: it comes from the seed of the input, or from its tape. */
uint64_t gate_input_number(void) { return input_number; }

void gate_seed(uint64_t seed)
{
    state = seed;
    input_number = drawn_value(seed);
}

static uint64_t fresh_rand(void)
{
    uint64_t z = (state += 0x9E3779B97F4A7C15ULL);
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ULL;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBULL;
    return z ^ (z >> 31);
}

uint64_t gate_rand(void) { return drawn_value(fresh_rand()); }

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
    uint64_t r = fresh_rand(), value;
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
    default: value = fresh_rand(); break;
    }
    value = drawn_value(value & mask) & mask;
    drawn[drawn_count++ % 8] = value;
    return value;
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

void gate_quiet(void) { quiet = 1; }

void gate_field(const char *label, const void *data, size_t size)
{
    if (quiet)
        return;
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

/* Which tape an input replays: first the kept ones as they are, then changed copies of them up to an eighth of
   the inputs. The rest are drawn afresh: with half of them taken by copies, a mistake that only one drawn value in
   a thousand shows was missed that fresh values had found. */
static void choose_tape(uint64_t index)
{
    gate_replay(0, 0);
    if (!kept)
        return;
    unsigned from = (unsigned)(index % kept);
    if (index < kept)
        gate_replay(kept_words[from], kept_length[from]);
    else if (index < inputs / 8) {
        uint64_t with = index * 0xA24BAED4963EE407ULL;
        for (unsigned i = 0; i < kept_length[from]; i++)
            changed[i] = kept_words[from][i];
        gate_change(changed, kept_length[from], &with);
        gate_replay(changed, kept_length[from]);
    }
}

void gate_case_begin(uint64_t index, int detail)
{
    choose_tape(index);
    record_room = 0;
    boundary = !tape_length && index % 4 == 3;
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
