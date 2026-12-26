// Clang returns this constant with mov $0xf9,%ax: all 16 bits are written. The C says int8_t f(void) { return -7; },
// and whoever reads 16 bits of it, as every caller does, gets 0xfff9. No warning.
#include <stdio.h>

__attribute__((noinline)) unsigned short f(void) { return 249; }

unsigned short (*volatile call)(void) = f;

int main(void) {
    printf("%u\n", call());
    return 0;
}
