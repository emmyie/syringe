// A struct is copied through a vector register, then something is called through a pointer. There is no floating
// point, so the call takes none.
#include <stdio.h>
struct pair { long a, b; };
struct pair src = { 3, 4 }, dst;
__attribute__((noinline)) long twice(long x) { return 2 * x; }
long (*hook)(long) = twice;
__attribute__((noinline)) long run(long x) { dst = src; return hook(x) + 1; }
int main(void) { long r = run(5); printf("%ld %ld\n", r, dst.b); return 0; }
