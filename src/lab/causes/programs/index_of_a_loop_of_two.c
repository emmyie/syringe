// i is 0 and then 1. The test ++i < 2 becomes "i == -1 or i == 0" on the old i; whoever then takes it that i can be
// -1 gives a[i] a base in front of a[], in the variable that lies there.
#include <stdio.h>
long before = 7;
short a[2] = {-1, -100};
__attribute__((noinline)) void copy(void) {
    unsigned i = 0;
    do
        a[1] = a[i];
    while (++i < 2);
}
int main(void) {
    copy();
    printf("%d %d %ld\n", a[0], a[1], before);
    return 0;
}
