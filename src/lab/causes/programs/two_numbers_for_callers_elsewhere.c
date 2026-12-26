/* Every function here gives back two numbers in two registers, and only other programs could show that anybody wants the
 * second. Often nothing in the code tells it from a number that was left there: a counter, or the rest of a division,
 * which the instruction makes whether anybody wants it or not. Then there has to be a warning. */
#include <stdio.h>
#include <string.h>
#include <stddef.h>
#include <stdlib.h>

typedef struct { const char *p; size_t n; } span;
typedef struct { long a, b; } two;

long g, tab[64];
#define E __attribute__((noinline, noclone))

E void *grab(size_t n) { return malloc(n); }
E void log_it(const char *s, size_t n) { g += s[0] + (long)n; }

E span find(const char *s, char c) { size_t i = 0; while (s[i] && s[i] != c) i++; return (span){ s, i }; }
E span trim(const char *s, size_t n) {
    while (n && *s == ' ') { s++; n--; }
    while (n && s[n - 1] == ' ') n--;
    return (span){ s, n };
}
E span copy(const char *s) { size_t n = strlen(s); char *q = grab(n + 1); memcpy(q, s, n + 1); return (span){ q, n }; }
E two divide(long a, long b) { long q = a / b; g = a - q * b; return (two){ q, a - q * b }; }
E two minmax(const long *v, int n) {
    two r = { v[0], v[0] };
    for (int i = 1; i < n; i++) { if (v[i] < r.a) r.a = v[i]; if (v[i] > r.b) r.b = v[i]; }
    return r;
}
E two swap(long a, long b) { return (two){ b, a }; }
E two keep(long a, long b) { tab[a & 63] = b; return (two){ a, b }; }
E two slot(long k) { long h = (k * 31) & 63; long old = tab[h]; tab[h] = k; return (two){ h, old }; }
E two count(const char *s) {
    long w = 0, l = 0;
    for (; *s; s++) { if (*s == ' ') w++; if (*s == '\n') l++; }
    return (two){ w, l };
}
E span logged(const char *s, size_t n) { log_it(s, n); return (span){ s, n }; }
E two total(const long *v, long n) { long s = 0; for (long i = 0; i < n; i++) s += v[i]; return (two){ s, n }; }
E two next(long *at) { long x = *at; *at = x + 1; return (two){ x, x + 1 }; }
E two bits(unsigned long x) { long n = 0; while (x) { n += x & 1; x >>= 1; } g += n; return (two){ (long)x, n }; }
E two load(long *p) { long v = p[1]; if (v < 0) return (two){ 0, 0 }; return (two){ p[0] + v, v }; }

/* Called through pointers, so that no call here says whom it is about. */
static span (*volatile find_)(const char *, char) = find;
static span (*volatile trim_)(const char *, size_t) = trim, (*volatile logged_)(const char *, size_t) = logged;
static span (*volatile copy_)(const char *) = copy;
static two (*volatile divide_)(long, long) = divide, (*volatile swap_)(long, long) = swap, (*volatile keep_)(long, long) = keep;
static two (*volatile minmax_)(const long *, int) = minmax;
static two (*volatile slot_)(long) = slot;
static two (*volatile count_)(const char *) = count;
static two (*volatile total_)(const long *, long) = total;
static two (*volatile next_)(long *) = next, (*volatile load_)(long *) = load;
static two (*volatile bits_)(unsigned long) = bits;

static void show(const char *name, two r) { printf("%s %ld %ld\n", name, r.a, r.b); }
static void text(const char *name, span r) { printf("%s %.3s %zu\n", name, r.p, r.n); }

int main(void) {
    long v[] = { 4, -9, 31, 7, 2 }, less[] = { 3, -1 };
    text("find", find_("one,two", ','));
    text("trim", trim_("   four  ", 9));
    text("copy", copy_("sixteen letters."));
    show("divide", divide_(1000, 37));
    show("minmax", minmax_(v, 5));
    show("swap", swap_(11, 22));
    show("keep", keep_(5, 77));
    show("slot", slot_(5));
    show("slot", slot_(5));
    show("count", count_("a b c\nd e\n"));
    text("logged", logged_("hello", 5));
    show("total", total_(v, 5));
    show("next", next_(&v[2]));
    show("bits", bits_(0xf0f1));
    show("load", load_(v + 2));
    show("load", load_(less));
    printf("%ld %ld\n", g, tab[27]);
    return 0;
}
