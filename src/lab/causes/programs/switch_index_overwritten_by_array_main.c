#include <stdio.h>
long straight(unsigned long which, unsigned value);
long far(unsigned long which, unsigned value);
int main(void) {
    for (unsigned i = 0; i < 64; i++) printf("%ld %ld ", straight(i % 4, i / 4), far(i % 16, i / 16 + i % 8));
    printf("\n");
    return 0;
}
