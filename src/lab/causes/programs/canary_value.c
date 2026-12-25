// The stack protector's canary slot becomes a value before the check is recognised. The function has to come out
// without the protector.
#include <stdio.h>
__attribute__((noinline)) long pick_one(unsigned long i, long v) {
    long cells[8] = {2, 7, 1, 8, 2, 8, 1, 8};
    cells[i & 7] = v;
    return cells[(i >> 3) & 7];
}
int main(void) { printf("%ld\n", pick_one(8, 40)); return 0; }
