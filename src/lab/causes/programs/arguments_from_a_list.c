/* Functions with a variable number of arguments that take them one by one. Taking one moves the list on, so each may be
   taken once and in the right order, also those that nobody uses. The first five lie in registers, the others on the
   stack. What a helper takes from the list that it gets is gone for the one that started it: it must not take from a
   copy. */
#include <stdarg.h>
#include <stdio.h>

__attribute__((noinline)) long sum(int n, ...) {
    va_list list;
    long all = 0;
    va_start(list, n);
    for (int i = 0; i < n; i++) all = all * 3 + va_arg(list, int);
    va_end(list);
    return all;
}

__attribute__((noinline)) int until(const char *first, ...) {
    va_list list;
    int letters = 0;
    va_start(list, first);
    for (const char *s = first; s; s = va_arg(list, const char *)) {
        letters = letters * 7 + s[0];
        for (; *s; s++) letters++;
    }
    va_end(list);
    return letters;
}

__attribute__((noinline)) long third(int n, ...) {
    va_list list;
    va_start(list, n);
    (void)va_arg(list, long);
    (void)va_arg(list, int);
    long x = va_arg(list, long);
    va_end(list);
    return x - n;
}

__attribute__((noinline)) long next(va_list list, int wide) {
    return wide ? va_arg(list, long) : va_arg(list, int);
}

__attribute__((noinline)) long two(va_list list) {
    long a = va_arg(list, long);
    long b = va_arg(list, long);
    return a - 2 * b;
}

__attribute__((noinline)) long by_helper(int n, ...) {
    va_list list;
    va_start(list, n);
    long a = next(list, 1);
    long b = next(list, 0);
    long c = va_arg(list, long);
    long d = two(list);
    va_end(list);
    return a + 10 * b + 100 * c + 1000 * d + n;
}

int main(void) {
    printf("%ld %ld %ld\n", sum(0), sum(3, 1, -2, 3), sum(9, 1, 2, 3, -4, 5, 6, 7, -8, 9));
    printf("%d %d\n", until("a", "bc", (char *)0), until("one", "two", "three", "four", "five", "six", "seven", "", (char *)0));
    printf("%ld\n", third(4, 1L << 40, -7, 1L << 33));
    printf("%ld\n", by_helper(1, -5L, 6, 7L, 8L, 1L << 35));
    return 0;
}
