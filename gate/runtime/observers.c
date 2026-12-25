/* The functions outside the module. Everything they are given is recorded, together with all globals at the
   moment of the call, so a store moved across a call is seen. Their names are replaced with -D in the renamed
   variant. */
#include "gate_rt.h"
#include <stdarg.h>
#include <stdio.h>

static void begin(uint32_t which)
{
    gate_calls++;
    gate_value("call", which);
    gate_snapshot();
}

void ext_note(int32_t a, uint64_t b)
{
    begin(1);
    gate_value("arg", (uint32_t)a);
    gate_value("arg", b);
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

uint32_t ext_get(uint32_t k)
{
    begin(2);
    gate_value("arg", k);
    return answer(((uint64_t)k << 8) + gate_calls);
}

uint32_t ext_peek(const void *p)
{
    begin(3);
    gate_value("arg", gate_normal(p));
    uint8_t first = *(const uint8_t *)p;
    gate_value("pointee", first);
    return answer(((uint64_t)first << 8) + gate_calls);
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
}

/* Writes one byte through the pointer. A value that the caller kept from before the call is then wrong. */
void ext_poke(void *p)
{
    begin(6);
    gate_value("arg", gate_normal(p));
    unsigned char *byte = p;
    gate_value("pointee", *byte);
    *byte = (unsigned char)answer(((uint64_t)*byte << 8) + gate_calls);
}

__attribute__((cold, noinline)) void ext_cold(uint32_t x)
{
    begin(5);
    gate_value("arg", x);
}
