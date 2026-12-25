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

static uint32_t answer(uint64_t x)
{
    x = (x ^ (x >> 31)) * 0x7fb5d329728ea185ULL;
    x = (x ^ (x >> 27)) * 0x81dadef4bc2dd44dULL;
    return (uint32_t)(x >> 33);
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
