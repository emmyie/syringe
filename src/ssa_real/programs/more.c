/* Variable numbers of arguments, addresses of arguments, and pointers to the ends of arrays. See plain.c for the
   comments. "..." stands for more arguments, and what
   follows the colon is how many of those each call in the function hands over. */
#include <stdarg.h>
#include <stdio.h>
#include <string.h>

int lines;
long last[4];

//! say i64 ... > -
void say(const char *format, ...) {
    va_list ap;
    va_start(ap, format);
    lines++;
    vprintf(format, ap);
    va_end(ap);
}

//! say_at i32 i64 ... > i32
int say_at(int level, const char *format, ...) {
    va_list ap;
    int n = 0;
    if (level > 2) return -1;
    va_start(ap, format);
    n = vfprintf(stderr, format, ap);
    va_end(ap);
    return n + level;
}

//! total i32 ... > i32
int total(int n, ...) {
    va_list ap;
    int s = 0;
    va_start(ap, n);
    while (n-- > 0) s += va_arg(ap, int);
    va_end(ap);
    return s;
}

//! sums i32 > i32 : 3 8
int sums(int a) { return total(3, a, 2, a * 2) + total(8, 1, 2, 3, 4, 5, 6, a, 8); }

//! tells i32 i64 > i32 : 2 0 4 6
int tells(int a, const char *b) {
    say("%d and %s\n", a, b);
    say("nothing\n");
    say_at(a, "%ld %d %d %d\n", (long)a * 3, a + 1, a + 2, a + 3);
    say_at(1, "%c%d%d%d%d%d\n", 'x', a, a + 1, a + 2, a + 3, a + 4);
    return a;
}

//! raise_ i64 i64 > -
void raise_(long *p, long by) { *p += by; }



// not yet: keeps_seventh
long keeps_seventh(long a, long b, long c, long d, long e, long f, long g, long h) {
    raise_(&g, a + b);
    raise_(&g, c + d);
    return g * e + f - h;
}

//! ends i64 > i64
long ends(const long *from) {
    long v[6];
    long *p;
    long s = 0;
    for (p = v; p != v + 6; p++) *p = *from++ * 2;
    for (p = v + 6; p != v;) s = s * 3 + *--p;
    return s;
}

//! two_arrays i64 i32 > i32
int two_arrays(const int *in, int n) {
    int a[8], b[8];
    int s = 0;
    for (int i = 0; i < 8; i++) { a[i] = in[i]; b[7 - i] = in[i] + 1; }
    for (int i = 1; i < 8; i++) s += a[i - 1] * b[i];
    return s + a[n & 7] + b[(n >> 3) & 7];
}

//! nested i64 i32 > i64
long nested(long *x, int n) {
    long keep[4] = {0, 1, 2, 3};
    long *best = &keep[1];
    for (int i = 0; i < n; i++) {
        long t = x[i];
        if (t > *best) best = &keep[i & 3];
        *best = t;
        raise_(best, i);
    }
    memcpy(last, keep, sizeof keep);
    return *best;
}

struct record { long id; char name[40]; int marks[6]; };

//! add_up i64 > i64
long add_up(const struct record *r) { long s = r->id; for (int i = 0; i < 6; i++) s += r->marks[i]; return s + r->name[0]; }

//! cleared i64 i32 > i32
int cleared(const char *s, int n) {
    int seen[256] = {0};
    int most = 0;
    for (; *s; s++) seen[(unsigned char)*s]++;
    for (int i = 0; i < 256; i++) if (seen[i] > most) most = seen[i];
    return most * n;
}

//! copied i64 i32 > i64
long copied(const struct record *from, int mark) {
    struct record mine = *from;
    mine.marks[mark & 3] = mark;
    mine.name[0]++;
    return add_up(&mine) + from->id;
}

//! passed i64 > i64
long passed(const struct record *from) { struct record a = *from, b = a; b.id = 7; return add_up(&a) * 3 + add_up(&b); }

int main(int argc, char **argv) {
    long v[8] = {1, 2, 3, 4, 5, 6, 7, argc};
    int w[8] = {8, 7, 6, 5, 4, 3, 2, argc};
    struct record r = {argc, "abc", {1, 2, 3, 4, 5, 6}};
    return cleared(argv[0], argc) + (int)copied(&r, argc) + (int)passed(&r) + sums(argc) + tells(argc, argv[0]) + (int)keeps_seventh(1, 2, 3, 4, 5, 6, argc, 8) + (int)ends(v) + two_arrays(w, argc) + (int)nested(v, 8);
}
