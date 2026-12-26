// A start and an end are given to a function, which walks from one to the other. Where the end is written is also
// where the next array begins, and only the callee could tell.
#include <stdio.h>
int a[4] = {1, 2, 3, 4};
int b[4] = {5, 6, 7, 8};
int c[4] = {9, 10, 11, 12};
int d[4] = {13, 14, 15, 16};
__attribute__((noinline)) long sum(int *p, int *end) {
    long s = 0;
    while (p != end) s += *p++;
    return s;
}
long total(void) { return sum(a, a + 4) * 100 + sum(c, c + 4); }
int main(void) { printf("%ld %d %d\n", total(), b[0], d[0]); return 0; }
