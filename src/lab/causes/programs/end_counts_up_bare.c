// As end_counts_up.c, but nothing begins where cells[] ends. The end must not become a bare number of the old
// program.
#include <stdio.h>
unsigned char bytes[16] = {1};
unsigned cells[16];
__attribute__((noinline)) unsigned stir(unsigned pick, unsigned fill) {
    unsigned sum = fill;
    for (int i = 0; i < 16; i++) {
        cells[i] ^= cells[pick & 15] < pick ? bytes[pick & 15] : fill;
        sum += cells[i];
    }
    return sum;
}
int main(void) {
    for (int i = 0; i < 16; i++) { cells[i] = 3 * i + 1; bytes[i] = 200 + i; }
    printf("%u\n", stir(5, 9));
    return 0;
}
