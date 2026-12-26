/* The callee never looks at its first argument, and whoever calls it knows: the register still holds what an earlier call
   left there. That is nobody's argument, and the callee's code settles it. */
#include <stdio.h>
long total;
__attribute__((noinline)) long twice(long x) { total += x; return 2 * x; }
__attribute__((noinline)) long second(long unused, long b) { return b * 3 + 1; }
__attribute__((noinline)) long both(long x) { long t = twice(x); return second(t, x) + t; }
__attribute__((noinline)) long down(long unused, long n) { return n < 2 ? n : down(unused, n - 1) + down(unused, n - 2); }
int main(void) { printf("%ld %ld %ld\n", both(4), down(0, 9), total); return 0; }
