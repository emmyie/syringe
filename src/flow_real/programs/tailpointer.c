/* A call through a pointer at the end of a function that has a frame: the pointer is read before a loop, kept over its
 * calls, and jumped to after the saved registers are given back. */
#include <stdio.h>

typedef long (*op)(long);

__attribute__((noinline)) long twice(long x) { return x * 2; }
__attribute__((noinline)) long more(long x) { return x + 3; }
__attribute__((noinline)) void step(long i) { fprintf(stderr, "%ld", i); }

__attribute__((noinline, noclone)) long run(const op *volatile table, long n, long x) {
    op f = table[x & 1];
    long sum = x;
    for (long i = 0; i < n; i++) {
        step(i);
        sum += i * x;
    }
    return f(sum);
}

struct named { const char *name; int flags; op call; };
struct named options[] = { { "none", 1, 0 }, { "twice", 0, twice }, { "more", 0, more }, { "again", 0, twice } };

/* The pointer is a member of an entry that a search stops at, and is loaded after the loop. */
__attribute__((noinline, noclone)) long chosen(const char *want, long x) {
    for (int i = 0; i < 4; i++) {
        step(i);
        if (options[i].name[0] == want[0]) {
            return options[i].call(x);
        }
    }
    return 0;
}

/* No frame at all: the pointer is an argument, moved aside and jumped to from inside the loop. */
struct entry { int key; long a, b, c; };

__attribute__((noinline, noclone)) long found(const struct entry *e, int key, op f, long n) {
    for (long i = 0; i < n; i++) {
        if (e[i].key == key) {
            return f(e[i].a + e[i].b + e[i].c);
        }
    }
    return -2;
}

struct entry entries[] = { { 1, 2, 3, 4 }, { 5, 6, 7, 8 } };

op table[] = { twice, more };

int main(int argc, char **argv) {
    printf("%ld %ld %ld\n", run(table, argc, argc), chosen("more", argc), found(entries, 5, more, argc + 1));
    return 0;
}
