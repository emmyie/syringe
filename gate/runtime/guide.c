/* Looks for inputs that reach something new, before any engine is asked anything. It is linked into a build of the
   original whose module reports the edges it takes and the values it compares, runs one function over and over, and
   keeps an input when that run took an edge more often than any kept one had. A new input is a fresh random one or a
   kept one with a few values changed, among them to values the program compared with something. What is kept is
   written to standard output; runs of the test programs begin with it (see gate_rt.c). */
#include "gate_rt.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define EDGES (1u << 16)
#define COMPARES 48
/* The search ends after this many edges at the latest, so that a function that does a lot for every input does not
   take a lot longer to search. A count, not a time: the same search keeps the same inputs on every machine. */
#define WORK (1u << 25)

static uint32_t edges, taken[EDGES];
static uint8_t reached[EDGES];          /* the buckets of counts that a kept input has had */

struct compare { uint64_t seen, wanted; unsigned size; };
static struct compare noted[COMPARES];
static unsigned notes;

static struct {
    uint64_t words[GATE_TAPE];
    unsigned length, notes;
    struct compare noted[COMPARES];
} kept[GATE_KEPT];
static unsigned count;

void __sanitizer_cov_trace_pc_guard_init(uint32_t *start, uint32_t *stop)
{
    for (uint32_t *guard = start; guard < stop; guard++)
        if (!*guard && edges < EDGES - 1)
            *guard = ++edges;
}

void __sanitizer_cov_trace_pc_guard(uint32_t *guard) { taken[*guard]++; }

static void note(uint64_t seen, uint64_t wanted, unsigned size)
{
    if (seen == wanted || notes == COMPARES)
        return;
    for (unsigned i = 0; i < notes; i++)
        if (noted[i].wanted == wanted && noted[i].size == size)
            return;
    noted[notes].seen = seen;
    noted[notes].wanted = wanted;
    noted[notes++].size = size;
}

#define COMPARE(bytes, type)                                                                                         \
    void __sanitizer_cov_trace_cmp##bytes(type a, type b) { note(a, b, bytes); note(b, a, bytes); }                  \
    void __sanitizer_cov_trace_const_cmp##bytes(type constant, type value) { note(value, constant, bytes); }
COMPARE(1, uint8_t)
COMPARE(2, uint16_t)
COMPARE(4, uint32_t)
COMPARE(8, uint64_t)

void __sanitizer_cov_trace_switch(uint64_t value, uint64_t *cases)
{
    for (uint64_t i = 0; i < cases[0]; i++)
        note(value, cases[2 + i], (unsigned)(cases[1] / 8));
}

/* How often an edge was taken, as in fuzzers: 1, 2, 3, 4-7, 8-15 or more. A loop that goes round a new number of
   times is something new. */
static unsigned bucket(uint32_t n) { return n <= 3 ? 1u << (n - 1) : n < 8 ? 8 : n < 16 ? 16 : 32; }

static uint64_t work;

static int anything_new(void)
{
    int found = 0;
    for (uint32_t edge = 1; edge <= edges; edge++) {
        work += taken[edge];
        if (taken[edge] && !(reached[edge] & bucket(taken[edge]))) {
            reached[edge] |= (uint8_t)bucket(taken[edge]);
            found = 1;
        }
    }
    return found;
}

static uint64_t random_state;

static uint64_t next(void)
{
    uint64_t z = (random_state += 0x9E3779B97F4A7C15ULL);
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ULL;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBULL;
    return z ^ (z >> 31);
}

/* A kept input with a few values changed: in half the cases towards a value that the program compared something
   with, else as gate_change does it. */
static unsigned change(uint64_t *words, unsigned parent)
{
    unsigned length = kept[parent].length;
    memcpy(words, kept[parent].words, length * sizeof *words);
    if (!kept[parent].notes || !length || next() % 2) {
        gate_change(words, length, &random_state);
        return length;
    }
    for (unsigned n = 1 + next() % 3; n; n--) {
        struct compare c = kept[parent].noted[next() % kept[parent].notes];
        uint64_t mask = c.size >= 8 ? ~0ULL : (1ULL << (8 * c.size)) - 1;
        unsigned start = (unsigned)(next() % length), at = start;
        /* If the value that was compared is one of the inputs, change that one. */
        for (unsigned i = 0; i < length; i++)
            if ((words[(start + i) % length] & mask) == (c.seen & mask)) {
                at = (start + i) % length;
                break;
            }
        words[at] = c.wanted + (next() % 4 == 0 ? next() % 3 - 1 : 0);
    }
    return length;
}

static void write_all(const void *data, size_t length)
{
    const char *bytes = data;
    while (length) {
        ssize_t written = write(1, bytes, length);
        if (written <= 0)
            _exit(98);
        bytes += written;
        length -= (size_t)written;
    }
}

int gate_guide(void (*run)(void), uint64_t seed, uint64_t tries)
{
    static uint64_t given[GATE_TAPE], used[GATE_TAPE];
    random_state = seed ^ 0x6A09E667F3BCC909ULL;
    gate_quiet();
    for (uint64_t t = 0; t < tries && count < GATE_KEPT && work < WORK; t++) {
        unsigned length = 0;
        if (count && next() % 4)
            length = change(given, (unsigned)(next() % count));
        gate_case_begin(t, 0);
        gate_replay(given, length);
        gate_record(used, GATE_TAPE);
        gate_seed(seed + t * 0x2545F4914F6CDD1DULL);
        memset(taken, 0, (edges + 1) * sizeof *taken);
        notes = 0;
        run();
        unsigned n = gate_recorded();
        if (anything_new()) {
            memcpy(kept[count].words, used, n * sizeof *used);
            kept[count].length = n;
            kept[count].notes = notes;
            memcpy(kept[count].noted, noted, notes * sizeof *noted);
            count++;
        }
    }
    uint64_t header = count;
    write_all(&header, sizeof header);
    for (unsigned i = 0; i < count; i++) {
        uint64_t length = kept[i].length;
        write_all(&length, sizeof length);
    }
    for (unsigned i = 0; i < count; i++)
        write_all(kept[i].words, kept[i].length * sizeof *kept[i].words);
    return 0;
}
