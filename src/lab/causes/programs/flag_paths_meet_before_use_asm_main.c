#include <stdio.h>
unsigned char mark, factor = 3;
unsigned look(const unsigned *items, unsigned n, int key);
int main(void) {
    unsigned a[4] = {1, 0x42, 20, 0x43};
    unsigned x = look(a, 4, 200);
    printf("%u %d\n", x, mark);
    unsigned y = look(a, 1, 0);
    printf("%u %d\n", y, mark);
    unsigned z = look(a, 0, 0);
    printf("%u %d\n", z, mark);
    return 0;
}
