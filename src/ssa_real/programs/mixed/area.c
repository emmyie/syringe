// Arguments on the stack whose address is used. mixed.py replaces one function after the other.

struct five { long a, b, c, d, e; };
struct small { int a, b, c, d, e; };

//- bump
void bump(long *p) { *p += 1; }

//- seventh
void bump(long *);
long seventh(long a, long b, long c, long d, long e, long f, long g) { bump(&g); return g + a; }

//- calls_seventh
long seventh(long, long, long, long, long, long, long);
long calls_seventh(long x) { long keep = x * 5; return seventh(x, 2, 3, 4, 5, 6, x ^ 3) + keep; }

//- both: the address of one, and the other directly.
void bump(long *);
long both(long a, long b, long c, long d, long e, long f, long g, long h) { bump(&h); return g * 100 + h; }

//- calls_both
long both(long, long, long, long, long, long, long, long);
long calls_both(long x) { long keep = x * 5; return both(1, 2, 3, 4, 5, 6, x, x + 1) + keep; }

//- raise_int
void raise_int(int *p, int by) { *p += by; }

//- eighth_int
void raise_int(int *, int);
int eighth_int(int a, int b, int c, int d, int e, int f, char g, int h) { raise_int(&h, g); return h * a; }

//- calls_eighth_int
int eighth_int(int, int, int, int, int, int, char, int);
int calls_eighth_int(int x) { int keep = x ^ 21; return eighth_int(x, 2, 3, 4, 5, 6, (char)x, x + 1) + keep; }

//- picks: which one is read is only known when it runs.
long picks(struct five s, int k) { return ((long *)&s)[k % 5]; }

//- calls_picks
long picks(struct five, int);
long calls_picks(int x) { struct five s = {x, x + 1, x + 2, x + 3, x + 4}; return picks(s, x) + s.b; }

//- adds_all
long adds_all(const struct five *s) { return s->a + 2 * s->b + 3 * s->c + 4 * s->d + 5 * s->e; }

//- hands_on: nothing here tells how large the structure is.
long adds_all(const struct five *);
long hands_on(int n, struct five s) { return adds_all(&s) + n; }

//- calls_hands_on
long hands_on(int, struct five);
long calls_hands_on(int x) { struct five s = {x, x + 1, x + 2, x + 3, x + 4}; return hands_on(x, s) - s.b; }

//- changes
long adds_all(const struct five *);
long changes(struct five s, int n) { s.b += n; s.e = n; return adds_all(&s) + s.a; }

//- calls_changes
long changes(struct five, int);
long calls_changes(int x) { struct five s = {x, x + 1, x + 2, x + 3, x + 4}; return changes(s, x) - s.b; }

//- main
int printf(const char *, ...);
long calls_seventh(long); long calls_both(long); int calls_eighth_int(int); long calls_picks(int); long calls_hands_on(int); long calls_changes(int);
int main(void) {
    for (int i = 1; i < 7; i++) {
        printf("%ld %ld %d\n", calls_seventh(i), calls_both(i), calls_eighth_int(i));
        printf("%ld %ld %ld\n", calls_picks(i), calls_hands_on(i), calls_changes(i));
    }
    return 0;
}
