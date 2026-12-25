// A function never reads its first parameter, so the caller leaves that register as the call before left it.
#include <stdio.h>
long total;
__attribute__((noinline)) void note(long x) { printf("note %ld\n", x); total += x; }
__attribute__((noinline)) long part(long unused, long b) { total += b; return b * 3; }
__attribute__((noinline)) long run(long x) { note(x); return part(x, x + 1) + 1; }
int main(void) { long r = run(5); printf("%ld\n", r + total - 5); return 0; }
