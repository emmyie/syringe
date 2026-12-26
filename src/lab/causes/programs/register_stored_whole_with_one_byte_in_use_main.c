#include <stdio.h>
void mark(char *spot) { *spot = 1; }
unsigned hoard(unsigned way, unsigned add);
int main(void) {
    for (unsigned n = 0; n < 16; n++) printf("%u %u\n", hoard(n, n * 37), hoard(n + 1, 300 - n));
    return 0;
}
