#include <stdarg.h>
#include <stdio.h>

/* The ninth fixed double lies on the stack, though registers for whole numbers are free. So the first variable argument on
   the stack is not the first argument there. */
__attribute__((noinline)) long behind(int n, double a, double b, double c, double d, double e, double f, double g, double h,
    double i, ...) {
    va_list l;
    long sum = 1;
    va_start(l, i);
    for (int k = 0; k < n; k++) sum = sum * 3 + va_arg(l, long);
    va_end(l);
    return sum;
}

int main(void) {
    printf("%ld\n", behind(2, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10L, 20L));
    printf("%ld\n", behind(8, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10L, 20L, 30L, 40L, 50L, 60L, 70L, 80L));
    return 0;
}
