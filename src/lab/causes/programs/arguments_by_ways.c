/* Functions that take their variable arguments one by one, but not always the same: how many depends on the way, or all of
   them go past the registers in the middle of a loop that the compiler unrolls. A compiler that sees how many are taken at
   most saves only so many registers, and one that sees that a way can never need the stack leaves out the question. */
#include <stdarg.h>
#include <stdio.h>
#define N __attribute__((noinline))

N long pick(int which, ...) {
    va_list list;
    va_start(list, which);
    long r;
    if (which) r = va_arg(list, long);
    else {
        int k = va_arg(list, int);
        r = k + va_arg(list, long);
    }
    va_end(list);
    return r;
}

N long three(int a, int b, int c, ...) {
    va_list list;
    va_start(list, c);
    long r = a + b * 2 + c * 3;
    for (int i = 0; i < 6; i++) r = r * 7 + va_arg(list, long);
    va_end(list);
    return r;
}

N long twice(int n, ...) {
    va_list list;
    long r = 0;
    va_start(list, n);
    for (int i = 0; i < n; i++) r = r * 5 + va_arg(list, long);
    va_end(list);
    va_start(list, n);
    if (n > 2) r -= va_arg(list, long) * 1000;
    va_end(list);
    return r;
}

N long kinds(const char *what, ...) {
    va_list list;
    long r = 0;
    va_start(list, what);
    for (; *what; what++) {
        if (*what == 'i') r = r * 3 + va_arg(list, int);
        else if (*what == 'l') r = r * 3 - va_arg(list, long);
        else if (*what == 's') r = r * 3 + va_arg(list, const char *)[0];
        else break;
    }
    va_end(list);
    return r;
}

int main(void) {
    printf("%ld %ld\n", pick(1, 5L << 33), pick(0, -4, 6L << 34));
    printf("%ld\n", three(1, 2, 3, 4L, -5L, 6L, 7L, 8L << 32, 9L));
    printf("%ld %ld %ld\n", twice(0), twice(2, 3L, 4L), twice(8, 1L, 2L, 3L, 4L, 5L, 6L, -7L, 8L));
    printf("%ld %ld\n", kinds(""), kinds("ilsslilis", -1, 2L, "c", "d", 5L << 32, -6, 7L, 8, "z"));
    return 0;
}
