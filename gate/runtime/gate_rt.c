#include "gate_rt.h"
#include <stdio.h>
#include <unistd.h>

#define OBJECTS 64
#define UNKNOWN 0xfefefefefefefefeULL

static struct { uintptr_t base; size_t size; } objects[OBJECTS];
static unsigned object_count;
static uint64_t state, input_hash, output_hash, *hash = &input_hash;
static int detail_on;
uint64_t gate_calls;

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

/* Values that are likely to matter: edges, small numbers, the constants of the function, and anything. */
uint64_t gate_pick(unsigned bits, const uint64_t *constants, unsigned count)
{
    uint64_t mask = bits >= 64 ? ~0ULL : (1ULL << bits) - 1;
    uint64_t r = gate_rand(), value;
    switch (r % 12) {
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
    (void)index;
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
