/* A list of variable arguments whose address lies in the middle of a structure, and only the address of the structure is
   handed on. The list is as much given away as if it were an argument itself. The second function reads the address back
   for itself too, which does not make it any less so. */
#include <stdarg.h>
#include <stdio.h>

struct message { const char *text; va_list *list; int code; };

__attribute__((noinline)) long take(struct message *m) {
    long all = m->code;
    for (const char *s = m->text; *s; s++) all = all * 5 + (*s == 'l' ? va_arg(*m->list, long) : va_arg(*m->list, int));
    return all;
}

__attribute__((noinline)) long tell(int code, const char *text, ...) {
    struct message m;
    va_list list;
    va_start(list, text);
    m.text = text;
    m.list = &list;
    m.code = code;
    long all = take(&m);
    va_end(list);
    return all + 1;
}

__attribute__((noinline)) long tell_rest(int code, const char *text, ...) {
    struct message m;
    va_list list;
    va_start(list, text);
    m.text = text;
    m.list = &list;
    m.code = code;
    long all = take(&m);
    all = all * 7 + va_arg(*m.list, long);
    va_end(list);
    return all;
}

int main(void) {
    printf("%ld %ld\n", tell(1, "il", -2, 1L << 34), tell(2, "liliil", 1L, 2, 3L << 33, 4, -5, 6L));
    printf("%ld %ld\n", tell_rest(3, "i", 7, 1L << 36), tell_rest(4, "llill", 1L, 2L, -3, 4L, 5L, 6L));
    return 0;
}
