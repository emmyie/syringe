// A struct is copied through a vector register, then a function is called that is hard itself. Its difficulty
// must not make the caller take floating-point arguments.
#include <stdio.h>
struct pair { long a, b; };
struct pair src = { 3, 4 }, dst;
__attribute__((noinline)) long report(long n) { printf("%.1f\n", (double)n); return n; }
__attribute__((noinline)) long run(long x) { dst = src; return report(x) + 1; }
int main(void) { long r = run(5); printf("%ld %ld\n", r, dst.b); return 0; }
