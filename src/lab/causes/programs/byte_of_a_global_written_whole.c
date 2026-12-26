// Only the low byte of g is read, so without symbols g is declared as one byte. But p may point to it, and four bytes
// are written there: a compiler may hold that no such write can touch an object of one byte, and read it first.
#include <stdio.h>
int g = 8;
unsigned char out = 249;
__attribute__((noinline)) void f(int *p) {
    *p = 0;
    out = g;
}
int main(void) {
    f(&g);
    printf("%d %d\n", out, g);
    return 0;
}
