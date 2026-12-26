// Clang counts a loop's index from a negative number up to zero and writes the address behind the last element it
// writes, plus that index. The address as written lies in the middle of the array, and the index is below zero for
// the whole loop. The array begins where the address and the lowest index say, not at the address.
#include <stdio.h>
unsigned before[8];
short row[64];
volatile char seen;

__attribute__((noinline)) void mark_row(int flags, int mode, char v) {
    for (int i = 0; i <= 50; i++) {
        if (flags & 1) {
            seen = v;
            row[i] = v;
        }
        if (mode == 2)
            break;
    }
}

int main(void) {
    mark_row(1, 0, 7);
    printf("%d %d %d %d\n", row[0], row[50], row[51], seen);
    mark_row(1, 2, 9);
    printf("%d %d %d\n", row[0], row[1], seen);
    return 0;
}
