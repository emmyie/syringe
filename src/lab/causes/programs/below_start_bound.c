// A pointer walks down first[] and stops at a plain number below its start, which lies inside the object in
// front. That object must not be named for it: placed apart, the pointer and the stop value belong to first[]
// only.
#include <stdio.h>
__attribute__((aligned(32))) short first[32];
__attribute__((aligned(32))) short second[32];
int hits;
__attribute__((noinline)) void walk(int limit, int again) {
    for (short *p = first; p != first - 16; p--) {
        hits += p[15] < limit;
        if (again != 1) break;
    }
}
int main(void) {
    for (int i = 0; i < 32; i++) { first[i] = i; second[i] = 100; }
    walk(8, 1);
    printf("%d\n", hits);
    return 0;
}
