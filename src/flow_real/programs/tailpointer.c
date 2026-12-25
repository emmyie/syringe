/* A call through a pointer at the end of a function that has a frame: the pointer is read before a loop, kept over its
 * calls, and jumped to after the saved registers are given back. */
#include <stdio.h>

typedef long (*op)(long);

__attribute__((noinline)) long twice(long x) { return x * 2; }
__attribute__((noinline)) long more(long x) { return x + 3; }
__attribute__((noinline)) void step(long i) { fprintf(stderr, "%ld", i); }

__attribute__((noinline, noclone)) long run(const op *volatile table, long n, long x) {
    op f = table[x & 1];
    long sum = x;
    for (long i = 0; i < n; i++) {
        step(i);
        sum += i * x;
    }
    return f(sum);
}

op table[] = { twice, more };

int main(int argc, char **argv) {
    printf("%ld\n", run(table, argc, argc));
    return 0;
}
