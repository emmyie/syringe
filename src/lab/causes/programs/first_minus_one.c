// The code holds the address one element below an array, with only padding there. It must be written from the
// array, not as a name that no rebuilt program defines.
#include <stdio.h>
char mark;
__attribute__((aligned(64))) long table[64];
__attribute__((noinline)) long weigh(unsigned n) {
    long s = 0;
    for (unsigned i = 1; i <= (n & 63); i++) s += table[i - 1] * (long)i;
    return s;
}
int main(void) {
    for (int i = 0; i < 64; i++) table[i] = i + 1;
    printf("%ld\n", weigh(5) + mark);
    return 0;
}
