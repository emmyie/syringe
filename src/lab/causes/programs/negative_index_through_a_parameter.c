// A number that is widened with its sign is an index into a parameter. It can be negative, though nothing is compared
// with anything: then what lies in front of the address is read or written, and a caller must not take that for unused.
// The C written for this was wrong once, and nothing said so.
#include <stdio.h>
__attribute__((noinline)) long take(const long *mid, int i) { return mid[i]; }
__attribute__((noinline)) void give(long *mid, int i, long v) { mid[i] = v; }
__attribute__((noinline)) long take_byte(const char *mid, signed char i) { return mid[i]; }
__attribute__((noinline)) long if_any(const long *mid, int i) { return i ? mid[i] : 0; }

__attribute__((noinline)) long asks_take(long x) { long t[4]; t[0] = 7; t[1] = x; t[2] = 9; t[3] = x * 3; return take(t + 3, -3) * 100 + take(t + 3, -1); }
__attribute__((noinline)) long asks_give(long x) { long t[4] = {x, x + 1, x + 2, x + 3}; give(t + 3, -2, x * 5); return t[1] * 1000 + t[3]; }
__attribute__((noinline)) long asks_byte(long x) { char t[4]; t[0] = 7; t[1] = (char)x; t[2] = 9; t[3] = 1; return take_byte(t + 3, -3); }
__attribute__((noinline)) long asks_if(long x) { long t[2]; t[0] = 5; t[1] = x; return if_any(t + 1, -1); }

int main(void) {
    for (long x = -2; x < 4; x++) printf("%ld %ld %ld %ld\n", asks_take(x), asks_give(x), asks_byte(x), asks_if(x));
    return 0;
}
