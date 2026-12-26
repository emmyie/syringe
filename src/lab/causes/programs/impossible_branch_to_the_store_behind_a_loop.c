// A loop unrolled twice, with one round peeled off before it or after it. With one round the compiler still writes
// the test for an even rounds, and that branch jumps to the store behind the loop with a register nobody has set. It
// cannot be taken: one is not even. The decompiler takes it for a real path.
#include <stdio.h>
unsigned short ring[16];
unsigned short weight[32];
unsigned short *last;
__attribute__((noinline)) unsigned short walk(unsigned rounds, unsigned k, unsigned short sum) {
    rounds &= 15;
    for (unsigned i = 0; i < rounds; i++) {
        last = &ring[(k + i) & 7];
        sum = (sum & (rounds - 1 - i)) - weight[sum & 31] + ring[(k + i) & 7];
    }
    return sum;
}
int main(void) {
    for (int i = 0; i < 16; i++) ring[i] = i * 7;
    for (int i = 0; i < 32; i++) weight[i] = i * 3;
    for (int n = 0; n < 16; n++) printf("%u %ld\n", walk(n, n + 3, 1000), last ? (long)(last - ring) : -1);
    return 0;
}
