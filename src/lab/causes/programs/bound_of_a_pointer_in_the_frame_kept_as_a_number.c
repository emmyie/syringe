// gcc -O0: the pointer lives in the frame, and the bound it is compared with stays the number 0x404022, which is
// where a begins. Relinked, the loop ends elsewhere. No warning.
#include <stdio.h>
unsigned char pad[2] = {9, 9};
unsigned short a[3] = {5, 6, 7};
__attribute__((noinline)) void look(long *p) { *p += 1; }
__attribute__((noinline)) long walk(void) {
    long sum = 0, v = 57;
    unsigned short *q = a + 2;
    while (q > a + 0) {
        look(&v);
        q -= 2;
        a[0] = *q;
        sum += *q;
    }
    return sum + v;
}
int main(void) { printf("%ld %d\n", walk(), a[0]); return 0; }
