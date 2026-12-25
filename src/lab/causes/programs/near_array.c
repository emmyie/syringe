// A number one element below an array lies inside the array in front of it. The other array must not be named
// for it.
#include <stdio.h>
long first_row[8], second_row[8];
__attribute__((noinline)) long sum_before(unsigned n) {
    long s = 0;
    for (unsigned i = 1; i <= (n & 7); i++) s += first_row[i - 1] * (long)i;
    return s;
}
int main(void) {
    for (int i = 0; i < 8; i++) { first_row[i] = i + 1; second_row[i] = 100; }
    printf("%ld\n", sum_before(5));
    return 0;
}
