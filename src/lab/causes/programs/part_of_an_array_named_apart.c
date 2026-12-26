// Without symbols, row and row + 5 are declared as two arrays, data_X and data_X+10. A compiler takes two declared
// variables to be apart, so it keeps what it read from the one across a write into the other. No warning.
#include <stdio.h>
#include <string.h>
unsigned short row[8] = {1, 2, 3, 4, 5, 6, 7, 8};

__attribute__((noinline)) unsigned f(unsigned p) {
    unsigned before = row[p % 8];
    memset(row + 5, 0, (p % 4) * sizeof(row[0]));
    return before * 100 + row[p % 8];
}

int main(void) {
    printf("%u\n", f(7));
    return 0;
}
