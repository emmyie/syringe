// A switch on a byte that the compiler knows to be one of a few values, so that it reads the table with no check at
// all. Only what follows the table shows how long it is.
#include <stdio.h>
struct spec { long pad; unsigned char type; };
volatile int noise;
__attribute__((noinline)) int route(const struct spec *s) {
    switch (s->type) {
    case 0: noise += 3; return 10;
    case 1: noise ^= 5; return 11;
    case 2: noise -= 7; return 12;
    case 3: noise *= 9; return 13;
    case 4: noise |= 11; return 14;
    case 5: noise &= 13; return 15;
    case 6: noise += 15; return 16;
    case 7: noise <<= 1; return 17;
    default: __builtin_unreachable();
    }
}
const char *const words = "what stands behind the table is some other thing that the program refers to";
int main(void) {
    for (int i = 0; i < 8; i++) {
        struct spec s = {0, (unsigned char)i};
        printf("%d ", route(&s));
    }
    puts("what stands behind the table");
    return 0;
}
