// A loop unrolled four times, followed by a loop for the rounds left over. For one to three rounds the compiler goes
// straight to the test "any left over?", which the long way shares. From there the answer is always yes, but the
// branch for no is in the code, and it leads to the store behind the loop with a register nobody has set on this way.
// Knowing that takes the range of the number and its low two bits: from 1 to 3, the remainder by 4 is not 0.
#include <stdio.h>
unsigned cell[4], shift;
unsigned position, shadow;
__attribute__((noinline)) unsigned mix(unsigned rounds, unsigned step, unsigned picked) {
    unsigned v = position, acc = cell[picked & 3];
    rounds &= 15;
    for (unsigned i = 0; i < rounds; i++) {
        acc ^= v + i;
        shadow = acc + v;
        v = v * 5 + step;
    }
    __asm__ volatile("" ::: "memory");
    cell[picked & 3] = acc + shift;
    position = v;
    return acc;
}
int main(void) {
    for (unsigned n = 0; n < 32; n++) {
        unsigned r = mix(n, n + 3, n);
        printf("%u %u %u\n", r, position, shadow);
    }
    return 0;
}
