// An array is cleared, read with an index that counts from 1, and filled again. The machine code reads it from the
// address of the element in front of it, which lies in the variable before. If the C clears one variable with memset
// and reads the other, a compiler may take the first memset for useless and leave it out.
#include <stdio.h>
#include <string.h>
// gcc puts these in memory the other way round, before right in front of cells.
long cells[64] = {9, 9, 9, 9};
long before = 4;
long room[7] = {1, 2, 3};
#define KEEP __asm__ volatile("" : : : "memory")

__attribute__((noinline)) long clear(long i) {
    memset(cells, 0, sizeof cells);
    KEEP;
    long old = cells[i - 1];
    KEEP;
    memset(cells, 0xff, sizeof cells);
    return old;
}

int main(void) {
    printf("%ld %ld\n", clear(2), clear(4));
    printf("%ld %ld\n", room[0] + before, cells[3]);
    return 0;
}
