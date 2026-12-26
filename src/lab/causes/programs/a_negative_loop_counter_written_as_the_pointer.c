// clang -O1 and -O2: a loop counts from -768 up to 0. The C makes the counter a pointer and adds the array's address
// to it, which is pointer arithmetic on a number. It prints right until it is built with traps. No warning.
#include <stdio.h>
struct e { unsigned long f0, f1; unsigned f2, f3; };
struct e m[32], w[32];
__attribute__((noinline)) unsigned long total(void) {
    unsigned long h = 0;
    for (int i = 0; i < 32; i++)
        h = h * 31 + m[i].f0 + w[i].f0 * 7 + m[i].f1 * 2 + w[i].f1 * 8 + m[i].f2 * 3UL + w[i].f2 * 9UL + m[i].f3 * 4UL + w[i].f3 * 10UL;
    return h;
}
int main(void) {
    for (int i = 0; i < 32; i++) { m[i].f0 = i; m[i].f1 = i + 1; m[i].f2 = i + 2; m[i].f3 = 3; w[i].f0 = 5 * i; w[i].f2 = 9; }
    printf("%lu\n", total());
    return 0;
}
