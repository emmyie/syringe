/* What lies at the stack pointer when a function is called through a pointer can be its seventh argument, or a variable of
   the caller. If its address is handed over in the same call it is a variable: the place of an argument belongs to the
   callee. Here it is a list of variable arguments, a structure, and once really an argument. */
#include <stdarg.h>
#include <stdio.h>
#define N __attribute__((noinline))

N static long fetch(long a, long b, const char *text, long c, va_list *list, long d) {
    long all = a + 2 * b + 3 * c + 4 * d;
    for (; *text; text++) all = all * 5 + (*text == 'l' ? va_arg(*list, long) : va_arg(*list, int));
    return all;
}
N static long pair(long a, long *two, long b) { return a * two[0] + b * two[1]; }
N static long seven(long a, long b, long c, long d, long e, long f, long g) { return a + 2 * b + 3 * c + 4 * d + 5 * e + 6 * f + 7 * g; }

N static long short_one(long a, va_list *list) { return a * 3 + va_arg(*list, long); }

long (*volatile fetcher)(long, long, const char *, long, va_list *, long) = fetch;
long (*volatile pairer)(long, long *, long) = pair;
long (*volatile taker)(long, long, long, long, long, long, long) = seven;

long (*volatile shorter)(long, va_list *) = short_one;

N long tell(long a, const char *text, ...) {
    va_list list;
    va_start(list, text);
    long all = fetcher(a, 7, text, 9, &list, 11);
    va_end(list);
    return all + 1;
}
N long tell_one(long a, ...) {
    va_list list;
    va_start(list, a);
    long all = shorter(a, &list);
    va_end(list);
    return all + 1;
}
N long both(long a, long b) {
    long two[2] = { b, a ^ b };
    long r = pairer(a, two, b + 1);
    return r + two[0];
}
N long all_seven(long a, long b) { return taker(a, b, a + 1, b + 1, a + 2, b + 2, a * b) + 1; }

int main(void) {
    printf("%ld %ld\n", tell(1, "il", -2, 1L << 34), tell(2, "lilliil", 1L, 2, 3L << 33, 4L, -5, 6, 7L));
    printf("%ld %ld\n", tell_one(1, 1L << 34), tell_one(2, -3L));
    printf("%ld %ld\n", both(3, 5), both(-7, 1L << 33));
    printf("%ld %ld\n", all_seven(3, 5), all_seven(-7, 1L << 33));
    return 0;
}
