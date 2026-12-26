// A function writes through a pointer it was given and reads a table's second element by name, before and after.
// Without symbols the decompiler declares that element as a number of its own. A C compiler knows how large a
// number is: a pointer's second element cannot be it, so it reads it once, although the caller passed the table.
#include <stdio.h>
long pair[2];
__attribute__((noinline)) long around(long *list, long value) {
    long before = pair[1];
    list[1] = value;
    return before * 1000 + pair[1];
}
int main(void) {
    pair[1] = 3;
    printf("%ld\n", around(pair, 7));
    return 0;
}
