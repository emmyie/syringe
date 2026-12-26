// A pointer that is handed in is kept in a local array, and only the address behind it gets out: who gets that goes down
// one and writes or reads through the pointer. The function that called has to know that its variable is touched.
#include <stdio.h>
__attribute__((noinline)) void fill(long **p, long v) { *p[-1] = v; }
__attribute__((noinline)) long take(long **p) { return *p[-1] + 1; }
__attribute__((noinline)) void writes(long *out, long v) { long *s[3]; s[0] = 0; s[1] = out; s[2] = 0; fill(&s[2], v); __asm__ volatile("" : : "r"(s) : "memory"); }
__attribute__((noinline)) long reads(long *in) { long *s[3]; s[0] = 0; s[1] = in; s[2] = 0; long r = take(&s[2]); __asm__ volatile("" : : "r"(s) : "memory"); return r; }
__attribute__((noinline)) void fill_again(long **end, long v) { long **p = end; while (*--p) **p += v; }
__attribute__((noinline)) void writes_two(long *a, long *b, long v) { long *s[4]; s[0] = 0; s[1] = a; s[2] = b; fill_again(s + 3, v); __asm__ volatile("" : : "r"(s) : "memory"); }

__attribute__((noinline)) long asks_write(long x) { long v = x; writes(&v, x * 5 + 1); return v; }
__attribute__((noinline)) long asks_read(long x) { long v = x * 3; long r = reads(&v); return r - x; }
__attribute__((noinline)) long asks_two(long x) { long a = x, b = x + 1; writes_two(&a, &b, 40); return a * 1000 + b; }

int main(void) {
    for (long x = -2; x < 4; x++) printf("%ld %ld %ld\n", asks_write(x), asks_read(x), asks_two(x));
    return 0;
}
