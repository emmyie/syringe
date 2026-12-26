// A function takes the address of a parameter that was passed on the stack, one byte of it. The decompiler makes
// that parameter eight bytes wide, so every caller has to give an upper part that nobody wrote: warnings at the
// caller's start, and halves of zeros in its C.
#include <stdio.h>
__attribute__((noinline)) void bump(void *at, unsigned long size) {
    for (unsigned long i = 0; i < size; i++) ((unsigned char *)at)[i]++;
}
__attribute__((noinline)) int take(int a, int b, int c, int d, int e, int f, signed char g, unsigned char h) {
    bump(&g, sizeof g);
    return a + b + c + d + e + f + g + h;
}
__attribute__((noinline)) int give(int x) { return take(1, 2, 3, 4, 5, 6, x, x + 1); }
int main(void) { printf("%d %d\n", give(7), give(200)); return 0; }
