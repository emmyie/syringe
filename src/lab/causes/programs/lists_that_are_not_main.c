#include <stdarg.h>
#include <stdio.h>
long beside(int n, ...), leaks(int n, ...), fills(int n, ...), skips(int n, ...), early(int n, ...);
long not_used_up(long a, long b, long c, long d, long e, long f, ...), two_lists(long a, long b, long c, long d, long e, long f, ...);
__attribute__((noinline)) long take(int n, va_list *list) { long r = 0; for (int i = 0; i < n; i++) r = r * 3 + va_arg(*list, long); return r; }
__attribute__((noinline)) long through(va_list **list) { return va_arg(**list, long) * 5; }
int main(void) {
    printf("%ld %ld\n", beside(2, 1L << 33, 2L, 3L, 4L, 5L), beside(7, 1L << 33, 2L, 3L, 4L, 5L, 6L, 1L << 34));
    printf("%ld\n", leaks(1, 1L << 33, 2L, 3L, 4L, 5L));
    printf("%ld\n", fills(1, 1L << 33, 2L, 3L, 4L, 5L));
    printf("%ld\n", skips(1, 1L << 33, 2L, 3L, 4L, 5L));
    printf("%ld\n", early(1, 1L << 33, 2L, 3L, 4L, 5L) & 0);
    printf("%ld\n", not_used_up(1, 2, 3, 4, 5, 6, 1L << 33, 8L) & 0);
    printf("%ld\n", two_lists(1, 2, 3, 4, 5, 6, 1L << 33, 8L, 9L));
    return 0;
}
