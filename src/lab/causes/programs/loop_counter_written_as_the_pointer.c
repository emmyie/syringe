// gcc -O0: the address table + 4 is taken for hash - 20, so the loop counter is written as the pointer and the
// rest as an index from it. When the counter is 0 the C adds to a null pointer: undefined, though it prints right.
#include <stdio.h>
struct row { short a[2]; signed char b[2]; } table[4] = {{{1, 1}, {2, 3}}, {{4, 4}, {5, 6}}, {{7, 7}, {8, 9}}, {{1, 1}, {11, 12}}};
static long hash = 5;
__attribute__((noinline)) void look(long *p) { *p += 1; hash++; }
__attribute__((noinline)) long total(void) {
    long sum = 0;
    unsigned long i = 4;
    long a = 94, b = 68;
    look(&a);
    while (i != 0) {
        look(&b);
        --i;
        for (int j = 0; j < 2; j++)
            sum = sum * 31 + table[i].b[j];
    }
    return sum + a + b;
}
int main(void) { printf("%ld %ld\n", total(), hash); return 0; }
