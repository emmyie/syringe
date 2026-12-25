// The seventh argument arrives on the stack and its address is taken. The compiler uses the caller's slot as the
// variable's home, so the slot has to become a variable of the function.
#include <stdio.h>
__attribute__((noinline)) void bump(long *p) { *p += 1; }
__attribute__((noinline)) long seventh(long a, long b, long c, long d, long e, long f, long g) {
    bump(&g);
    return g + a;
}
int main(void) { printf("%ld\n", seventh(1, 2, 3, 4, 5, 6, 7)); return 0; }
