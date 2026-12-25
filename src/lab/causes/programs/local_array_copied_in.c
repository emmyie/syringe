// A local array is filled by a copy from constant data. The length of the copy says how far the constants go, so
// nothing has to be warned about.
#include <stdio.h>
__attribute__((noinline)) long total(unsigned n) {
    long steps[8] = {3, 1, 4, 1, 5, 9, 2, 6};
    return steps[n & 7] + steps[(n + 1) & 7];
}
int main(void) { printf("%ld\n", total(2)); return 0; }
