// A struct of two longs comes back in two registers, the second a constant. Both halves are results.
#include <stdio.h>
long g = 5;
struct pair { long a, b; };
__attribute__((noinline)) struct pair two(long x) { struct pair p = {x + g, -3}; return p; }
int main(void) { struct pair p = two(7); printf("%ld %ld\n", p.a, p.b); return 0; }
