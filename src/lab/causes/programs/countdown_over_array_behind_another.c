// Two arrays lie one behind the other. The second is counted through from the back, several elements a round, so the
// compiler writes addresses a few bytes in front of it, which are bytes of the first. The first is also indexed, so
// it is an array of unknown length to the decompiler, and everything in the second becomes a part of it. Nothing is
// warned. The C is right only while the two stay where they were.
#include <stdio.h>
unsigned long ledger[4];
unsigned int shelf[16];
unsigned int *mark;

__attribute__((noinline)) unsigned stock(unsigned n, unsigned k) {
    ledger[k & 3] += n;
    mark = &shelf[k & 7];
    for (unsigned j = n & 15; j; j--)
        shelf[j - 1] += 100;
    return *mark + (unsigned)ledger[n & 3];
}

int main(void) {
    for (int i = 0; i < 16; i++) shelf[i] = i;
    unsigned a = stock(7, 2);
    printf("%u %u %u %lu\n", a, shelf[0], shelf[6], ledger[2]);
    return 0;
}
