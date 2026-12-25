// The pointer starts at second[] + index and the stop value adds the same index to a number below second[]. Both
// must be written from second[], or the loop does not end when the arrays move.
#include <stdio.h>
__attribute__((aligned(32))) char second[32];
__attribute__((aligned(32))) char first[32];
int hits;
__attribute__((noinline)) void walk(unsigned where, int limit) {
    char *start = second + (where & 7);
    char *p = start;
    do {
        hits += p[3] < limit;
        p--;
    } while (p != start - 4);
}
int main(void) {
    for (int i = 0; i < 32; i++) { second[i] = i; first[i] = 100; }
    walk(1, 8);
    printf("%d\n", hits);
    return 0;
}
