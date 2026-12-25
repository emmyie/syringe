// One array on the stack, walked by a pointer and written at a fixed place under a condition. Cut into several
// variables, the store is lost.
#include <stdio.h>
__attribute__((noinline)) long total(int k, long x) {
    long shelf[11] = {2, 7, 1, 8, 2, 8, 1, 8, 28, 4, 4};
    long sum = 0;
    if (k == 1)
        shelf[7] = x;
    for (long *at = shelf; at < shelf + 11; at++)
        sum += *at;
    return sum;
}
int main(void) { printf("%ld %ld\n", total(0, 100), total(1, 100)); return 0; }
