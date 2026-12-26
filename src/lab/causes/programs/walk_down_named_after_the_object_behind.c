// A pointer walks down through an array, and afterwards something a few places above where it stopped is read. The
// decompiler adds the highest the pointer can have been to the largest such step, finds that this lands in the
// object behind the array, and names the start of the walk after that object: "&margin - 22" instead of "&row[5]".
// It says nothing. At run time the sum never gets that far. Right only while the two objects touch.
#include <stdio.h>
short row[16];
int margin;
__attribute__((noinline)) long walk(long key, unsigned k) {
    short *p = row + 5;
    while (p > row && *p > key) p--;
    return p[(k & 3) + 8] + margin;
}
int main(void) {
    margin = 5;
    for (int i = 0; i < 16; i++) row[i] = i + 1;
    for (int k = 0; k < 24; k++) printf("%ld ", walk(k % 6, k % 6));
    printf("\n");
    return 0;
}
