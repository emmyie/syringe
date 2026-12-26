#include <stdio.h>
// Clang turns the switch into a table and reads table[x - 1] as *(table - 8 + 8x). What lies 8 bytes below the table
// is the middle of limits, so the C reads limits[x + 1] (u64) and no warning is given.

const unsigned limits[4] = {11, 22, 33, 44};

__attribute__((noinline)) unsigned long price(long x) {
    switch (x) {
    case 1: return 5000;
    case 2: return 77;
    case 3: return 123456;
    case 4: return 9;
    case 5: return 100000;
    case 6: return 31337;
    case 7: return 2;
    case 8: return 888;
    case 9: return 41;
    }
    return 0;
}

int main(int argc, char **argv) {
    printf("%lu %lu %u\n", price(argc), price(argc + 8), limits[argc & 3]);
    return 0;
}
