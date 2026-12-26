// The walking pointer is one of two in an array of the frame, chosen by a number, so nothing follows it.
#include <stdio.h>
int a[4] = {1, 2, 3, 4};
int b[4] = {5, 6, 7, 8};
int c[4] = {9, 10, 11, 12};
int d[4] = {13, 14, 15, 16};
long total(int k) {
    long s = 0;
    int *q[2];
    q[0] = a;
    q[1] = c;
    for (; q[k & 1] != ((k & 1) ? c + 4 : a + 4); q[k & 1]++) s += *q[k & 1];
    return s;
}
int main(void) { printf("%ld %ld %d %d\n", total(0), total(1), b[0], d[0]); return 0; }
