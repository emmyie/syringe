/* A list of variable arguments whose address goes into a variable. Somebody else gets the address of that variable, so the
   function has to fetch it again, and then it takes the next argument through it. The fields that it reads there are laid
   out otherwise on every machine: C that reads them as numbers is right on this one only. */
#include <stdarg.h>
#include <stdio.h>
#define N __attribute__((noinline))

N long through(va_list **list) { return va_arg(**list, long) * 5; }

N long shared(int n, ...) {
    va_list list, *one = &list;
    va_start(list, n);
    long r = through(&one);
    r += va_arg(*one, long);
    va_end(list);
    return r;
}

int main(void) {
    printf("%ld\n", shared(1, 1L << 33, 2L));
    return 0;
}
