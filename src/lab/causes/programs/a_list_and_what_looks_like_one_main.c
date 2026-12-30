#include <stdarg.h>
#include <stdio.h>
struct three { long x[3]; };
long anew(int n, ...);
long spill(long a, long b, long c, struct three s);
__attribute__((noinline)) long mixed(const long *two, const struct three *s) { return two[0] * 3 + two[1] * 5 + s->x[0] * 7 + s->x[1] * 11 + s->x[2] * 13; }
long asks(long (**f)(long, va_list *), long a, ...);
static long six(long a, va_list *list) { for (int i = 0; i < 6; i++) a = a * 3 + va_arg(*list, long); return a; }
long (*pointer)(long, va_list *) = six;
int main(void) {
    printf("%ld\n", asks(&pointer, 5, 1L << 33, -2L, 3L, 4L, 5L << 32, 6L));
    printf("%ld %ld\n", anew(4, 1L << 33, 5L, 0L, 0L, 0L), anew(3, 11L, 1L << 34, -5L, 6L, 7L));
    printf("%ld\n", spill(2, 1L << 33, 1000003, (struct three){{17, 19, 1L << 35}}));
    return 0;
}
