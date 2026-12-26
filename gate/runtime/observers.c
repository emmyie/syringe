/* The functions outside the module. Everything they are given is recorded, together with all globals at the
   moment of the call, so a store moved across a call is seen. Their names are replaced with -D in the renamed
   variant. */
#include "gate_rt.h"
#include <stdarg.h>
#include <stdio.h>

void gate_disturb(uint64_t from);   /* in the driver: change some of the globals */

#define HANDED 4096     /* more than any program hands out; what claims more is recorded and left alone */

static void begin(uint32_t which)
{
    gate_calls++;
    gate_value("call", which);
    gate_snapshot();
}

/* Code outside may write any global that it can name, so after some calls some of them are different: an answer that
   reads one on the wrong side of a call is then wrong. It comes after the recording, which shows what the caller
   had there when it called. The result is what to put above a narrow return value: no convention says what is
   there, so an answer may not rely on it. */
static uint64_t outside(uint64_t x)
{
    uint64_t from = gate_mix(x + gate_input_number() * 0x9E3779B97F4A7C15ULL + gate_calls);
    gate_disturb(gate_next(&from));
    return gate_next(&from) << 32;
}

void ext_note(int32_t a, uint64_t b)
{
    begin(1);
    gate_value("arg", (uint32_t)a);
    gate_value("arg", b);
    outside(b ^ (uint32_t)a);
}

/* What an outside function hands back. It depends on what it is given, on how many calls there have been and on
   the input, so that it is not the same every time the same is asked. All 32 bits take part, and one answer in
   four is a value that code is likely to single out. */
static uint32_t answer(uint64_t x)
{
    static const uint32_t singled_out[] = {0, 1, 2, 3, 0x7f, 0x80, 0xff, 0x7fff, 0x8000, 0xffff, 0x7fffffff,
                                           0x80000000u, 0x80000001u, 0xfffffffeu, 0xffffffffu, 100};
    x += gate_input_number();
    x = (x ^ (x >> 31)) * 0x7fb5d329728ea185ULL;
    x = (x ^ (x >> 27)) * 0x81dadef4bc2dd44dULL;
    x ^= x >> 31;
    if ((x & 3) == 0)
        return singled_out[(x >> 2) % (sizeof singled_out / sizeof *singled_out)];
    return (uint32_t)(x >> 32);
}

/* The return types here are twice as wide as the programs declare them: that fills the other half. */
uint64_t ext_get(uint32_t k)
{
    begin(2);
    gate_value("arg", k);
    uint64_t result = answer(((uint64_t)k << 8) + gate_calls);
    return result | outside(k);
}

/* All that is handed to an outside function: recorded, and summed up for what depends on it. */
static uint64_t handed(const void *p, uint64_t size)
{
    gate_value("arg", gate_normal(p));
    gate_value("size", size);
    uint64_t sum = 0xcbf29ce484222325ULL;
    if (size <= HANDED) {
        gate_field("pointee", p, size);
        for (uint64_t i = 0; i < size; i++)
            sum = (sum ^ ((const unsigned char *)p)[i]) * 0x100000001b3ULL;
    }
    return sum;
}

uint64_t ext_peek(const void *p, uint64_t size)
{
    begin(3);
    uint64_t sum = handed(p, size);
    uint64_t result = answer(sum + gate_calls);
    return result | outside(sum);
}

void ext_log(const char *format, ...)
{
    char text[256];
    va_list args;
    va_start(args, format);
    int length = vsnprintf(text, sizeof text, format, args);
    va_end(args);
    begin(4);
    gate_field("text", text, length < 0 ? 0 : (size_t)length < sizeof text ? (size_t)length : sizeof text - 1);
    outside((uint64_t)length);
}

/* Writes over everything it is handed. A value that the caller kept from before the call is then wrong, and so is
   a variable that was made smaller, or split into several. */
void ext_poke(void *p, uint64_t size)
{
    begin(6);
    uint64_t sum = handed(p, size);
    outside(sum);
    if (size <= HANDED) {
        /* In elements of one width, so that small values turn up whatever the type is. What is handed over in one
           variable says its width; for more, any width. */
        unsigned char *bytes = p;
        uint64_t from = gate_mix(sum + gate_input_number() * 0x9E3779B97F4A7C15ULL + gate_calls), value = 0;
        uint64_t width = size == 1 || size == 2 || size == 4 || size == 8 ? size : 1ull << (gate_next(&from) % 4);
        for (uint64_t i = 0; i < size; i++, value >>= 8) {
            if (i % width == 0)
                value = gate_other(&from);
            bytes[i] = (unsigned char)value;
        }
    }
}

__attribute__((cold, noinline)) void ext_cold(uint32_t x)
{
    begin(5);
    gate_value("arg", x);
    outside(x);
}
