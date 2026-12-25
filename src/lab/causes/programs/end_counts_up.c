// The loop walks cells[] with a negative offset that counts up to zero, so the number in the code is the end of
// cells[]. Another array that happens to begin there must not be named for it.
#include <stdio.h>
unsigned cells[16];
unsigned char bytes[16];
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
