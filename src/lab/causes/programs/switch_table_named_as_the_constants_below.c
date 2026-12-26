// GCC reads the table of price as movzbl table-17(x). That address lies in limits, which is in front of the table,
// and the C takes it as limits[x + 7]: no warning. -fno-toplevel-reorder only fixes which of the two comes first.
#include <stdio.h>

__attribute__((noinline)) unsigned char price(long x) {
    switch (x) {
    case 17: return 160;
    case 18: return 66;
    case 19: return 190;
    case 20: return 92;
    case 21: return 204;
    case 22: return 177;
    default: return 238;
    }
}

const unsigned char limits[24] = {11, 22, 33, 44, 55, 66, 77, 88, 99, 11, 22, 33, 44, 55, 66, 77, 88, 99, 1, 2, 3, 4, 5, 6};

int main(void) {
    unsigned sum = 0, other = 0;
    for (long x = 0; x < 40; x++) {
        sum = sum * 31 + price(x);
        other = other * 31 + limits[x % 24];
    }
    printf("%u %u\n", sum, other);
    return 0;
}
