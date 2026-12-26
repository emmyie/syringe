// Before clang runs a loop over an array in vector registers, it tests that the byte the loop reads again and again
// does not lie inside the array: from the address of the array up to the address behind it. The address behind it is
// where the next variable begins, and there it is taken for that variable. Once the two are moved apart the test
// answers wrongly, and the loop reads the byte once although it changes under it. The engine warns at the comparison.
#include <stdio.h>
unsigned char heap[32];
long beyond;

__attribute__((noinline)) void drain(const unsigned char *rate, unsigned char unit) {
    for (int i = 0; i < 32; i++)
        heap[i] -= unit << (rate[0] & 7);
}

int main(void) {
    for (int i = 0; i < 32; i++) heap[i] = 9 * i + 1;
    beyond = 4;
    unsigned char two = 2;
    drain(&two, 3);
    drain(&heap[3], 5);
    for (int i = 0; i < 32; i++) printf("%d ", heap[i]);
    printf("%ld\n", beyond);
    return 0;
}
