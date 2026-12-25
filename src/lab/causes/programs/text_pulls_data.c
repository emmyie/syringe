// As text_before_data.c, with a function that also reads the large table and a local array copied from
// constants.
#include <stdio.h>
extern const unsigned char bulk_data[8192];
__attribute__((noinline)) void announce(const char *what, long x) { printf("%s %ld\n", what, x); }
__attribute__((noinline)) long pick_step(long i) {
    long steps[12] = {2, 7, 1, 8, 2, 8, 1, 8, 28, 4, 5, 9};
    announce("value", i);
    return steps[i & 7] + bulk_data[i & 7];
}
int main(void) { printf("%ld\n", pick_step(3)); return 0; }
