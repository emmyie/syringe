// gcc -O0: the address is i + mid in a register that first held i. The C takes i for the pointer and mid for the number
// added to it, so put(mid, 0, v) is pointer arithmetic on a null pointer. Right until built with traps. No warning.
#include <stdio.h>
unsigned char a[8];
__attribute__((noinline)) void put(unsigned char *mid, long i, unsigned char v) { mid[i] = v; }
int main(void) {
    for (long i = -4; i < 4; i++) put(a + 4, i, i + 9);
    for (int i = 0; i < 8; i++) printf("%d ", a[i]);
    printf("\n");
    return 0;
}
