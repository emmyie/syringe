/* Functions that get a list of variable arguments, as vprintf does, and take from it. All of va_arg is in them then, as reads
   of the four fields that the list has on this machine. On any other it is laid out otherwise, so the same C is wrong there,
   and a warning has to say so. The last two are right everywhere: one asks for another bound, and
   one asks about another number than it counts up. */
#include <stdarg.h>
#include <stdio.h>
#define N __attribute__((noinline))

N long one(va_list *list) { return va_arg(*list, long) - 1; }

N long several(int n, va_list list) {
    long r = 0;
    while (n--) r = r * 3 + va_arg(list, long);
    return r;
}

N long from_a_copy(int n, va_list list) {
    va_list mine;
    long r = 0;
    va_copy(mine, list);
    while (n--) r = r * 5 + va_arg(mine, long);
    va_end(mine);
    return r;
}

struct message { int n; va_list *list; };
N long in_a_structure(struct message *m) { return va_arg(*m->list, long) * m->n; }

struct store { unsigned used, most; long *next; char *area; };
N long from_a_store(struct store *s) {
    if (s->used > 100) return *s->next++;
    long v = *(long *)(s->area + s->used);
    s->used += 8;
    return v;
}

N long two_numbers(struct store *s) {
    if (s->most > 47) s->used += 8;
    return s->most;
}

N long with(int which, ...) {
    va_list list;
    va_start(list, which);
    struct message m = {which, &list};
    long r = which == 1 ? one(&list) : which < 10 ? several(which, list) : which < 20 ? from_a_copy(which - 10, list) : in_a_structure(&m);
    va_end(list);
    return r;
}

int main(void) {
    long numbers[16];
    for (int i = 0; i < 16; i++) numbers[i] = i * 1000L;
    struct store s = {96, 200, numbers, (char *)numbers};
    printf("%ld %ld\n", with(1, 1L << 33), with(8, 1L, 2L, 3L, 4L, 5L, 6L << 32, 7L, 8L));
    printf("%ld %ld\n", with(17, 1L, 2L, 3L << 33, 4L, 5L, 6L, 7L), with(20, 1L << 34));
    for (int i = 0; i < 3; i++) printf("%ld\n", from_a_store(&s));
    printf("%ld\n", two_numbers(&s) + s.used);
    s.most = 47;
    printf("%ld\n", two_numbers(&s) + s.used);
    return 0;
}
