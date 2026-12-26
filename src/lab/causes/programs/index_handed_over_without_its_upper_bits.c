// An index that comes in from outside with other upper bits than its distance has: the program multiplies it by 4 in
// unsigned arithmetic, where they fall out. In the machine code this looks like a[i], and so the C says a1[i], where the
// index as a number is far outside. The numbers printed are right, and with traps for undefined behaviour it stops.
//
// Nothing in the function tells the two apart. Taking an index from outside as the index it looks like is an assumption
// (A3), and this is the program that breaks it.
#include <stdio.h>
__attribute__((noinline)) int element(const int *a, unsigned long i) {
    return *(const int *)((unsigned long)a + i * 4);
}
int main(void) {
    int a[8];
    for (int n = 0; n < 8; n++) a[n] = n * n + 3;
    for (unsigned long n = 0; n < 8; n++) printf("%d %d\n", element(a, n), element(a, n + (1ul << 62)));
    return 0;
}
