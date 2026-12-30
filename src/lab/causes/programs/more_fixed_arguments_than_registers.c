/* Functions with a variable number of arguments whose fixed ones fill all registers for whole numbers, and with some of them
   on the stack. None of the registers has to be saved for the list then, so only the list itself tells how many are fixed:
   it begins behind them. */
#include <stdarg.h>
#include <stdio.h>
#define N __attribute__((noinline))

N long take(int n, va_list *list) { long r = 0; for (int i = 0; i < n; i++) r = r * 3 + va_arg(*list, long); return r; }

N long six(long a, long b, long c, long d, long e, int n, ...) {
    va_list list;
    va_start(list, n);
    long r = take(n, &list);
    va_end(list);
    return r + a + 2 * b + 3 * c + 4 * d + 5 * e;
}
N long eight(long a, long b, long c, long d, long e, long f, long g, int n, ...) {
    va_list list;
    va_start(list, n);
    long r = take(n, &list);
    va_end(list);
    return r + a + 2 * b + 3 * c + 4 * d + 5 * e + 6 * f + 7 * g;
}
/* The seventh is never used. */
N long one_unused(long a, long b, long c, long d, long e, long f, long g, long h, int n, ...) {
    va_list list;
    va_start(list, n);
    long r = take(n, &list);
    va_end(list);
    return r + a + 2 * b + 3 * c + 4 * d + 5 * e + 6 * f + 8 * h;
}
/* Takes them itself. */
N long own(long a, long b, long c, long d, long e, long f, int n, ...) {
    va_list list;
    long r = a + b + c + d + e + f;
    va_start(list, n);
    for (int i = 0; i < n; i++) r = r * 3 + va_arg(list, long);
    va_end(list);
    return r;
}

int main(void) {
    printf("%ld %ld\n", six(1, 2, 3, 4, 5, 0), six(1, 2, 3, 4, 5, 3, 1L << 33, -2L, 3L));
    printf("%ld %ld\n", eight(1, 2, 3, 4, 5, 6, 7, 0), eight(1, 2, 3, 4, 5, 6, 1L << 34, 2, -5L, 1L << 33));
    printf("%ld\n", one_unused(1, 2, 3, 4, 5, 6, 7, 8, 2, 1L << 33, -9L));
    printf("%ld %ld\n", own(1, 2, 3, 4, 5, 6, 0), own(1, 2, 3, 4, 5, 6, 4, 1L << 33, -2L, 3L, 4L));
    return 0;
}
