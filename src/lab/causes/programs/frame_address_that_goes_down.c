// The address of a later part of a local object gets out, and what lies in front of it is read or written through it.
#include <stdio.h>
struct link { long next; };
struct item { long value, count; struct link link; };
long *kept;
__attribute__((noinline)) long peek(long *p) { return p[-1] * 3 + p[0]; }
__attribute__((noinline)) void poke(long *p, long v) { p[-1] = v; p[-2] += v; }
__attribute__((noinline)) long *same(long *p) { __asm__ volatile("" : "+r"(p)); return p; }
__attribute__((noinline)) long from_kept(void) { return kept[-1] - kept[-2]; }
__attribute__((noinline)) long of_link(struct link *l) { struct item *i = (struct item *)((char *)l - 16); i->count++; return i->value; }
long (*volatile through)(long *) = peek;

__attribute__((noinline)) long read_below(long x) { long s[4]; s[0] = x; s[1] = x + 5; s[2] = x * 2; s[3] = 1; return peek(&s[2]); }
__attribute__((noinline)) long written_below(long x) { long s[4] = {x, x + 1, x + 2, x + 3}; poke(&s[2], x * 7); return s[0] * 100 + s[1]; }
__attribute__((noinline)) long given_back(long x) { long s[4] = {x, x, x, x}; long *p = same(&s[2]); p[-1] = 9; p[-2] = x + 4; return s[1] * 10 + s[0]; }
__attribute__((noinline)) long kept_below(long x) { long s[3]; s[0] = x; s[1] = x * x; s[2] = 0; kept = &s[2]; long r = from_kept(); kept = 0; return r; }
__attribute__((noinline)) long by_pointer(long x) { long s[3]; s[0] = 1; s[1] = x ^ 6; s[2] = x; return through(&s[2]); }
__attribute__((noinline)) long container(long x) { struct item i = {x, x + 8, {0}}; long r = of_link(&i.link); return r * 10 + i.count; }
__attribute__((noinline)) long end_first(long x) { long s[4]; long *p = same(s + 4); while (p != s) *--p = x++; return s[0] * 1000 + s[1] * 100 + s[2] * 10 + s[3]; }

int main(void) {
    for (long x = -2; x < 4; x++)
        printf("%ld %ld %ld %ld %ld %ld %ld\n", read_below(x), written_below(x), given_back(x), kept_below(x), by_pointer(x), container(x), end_first(x));
    return 0;
}
