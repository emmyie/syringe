// Reversing an array in place. The compiler reaches the mirrored element by "index xor 0x7ffffffffffffffe", a constant
// whose top bit it dropped because the scaling by 2 drops it anyway. The C writes the xor and the addition in int64_t,
// where the addition overflows. The answer prints the right numbers until it is built with traps for undefined
// behaviour, where it stops.
#include <stdio.h>
__attribute__((noinline)) void mirror(unsigned short *row, unsigned long n) {
    for (unsigned long i = 0; i < n / 2; i++) {
        unsigned short t = row[i];
        row[i] = row[n - 1 - i];
        row[n - 1 - i] = t;
    }
}
int main(void) {
    unsigned short row[16];
    for (unsigned n = 0; n <= 16; n++) {
        for (int i = 0; i < 16; i++) row[i] = i * 5 + 1;
        mirror(row, n);
        for (int i = 0; i < 16; i++) printf("%u ", row[i]);
        printf("\n");
    }
    return 0;
}
