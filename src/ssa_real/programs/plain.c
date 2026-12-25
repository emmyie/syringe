/* Functions with every sort of argument and result. What each takes and gives is in the comment in front of it, which
   the test reads: i and the width for whole numbers and pointers, f and the width for floating-point ones, - for
   nothing. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int counter;
long table[16];
double total;

struct node { struct node *next; int key; char name[12]; };

//! sum i64 i32 > i32
int sum(const int *p, int n) { int s = 0; for (int i = 0; i < n; i++) s += p[i]; return s; }

//! sort i64 i32 > -
void sort(int *v, int n) {
    for (int i = 1; i < n; i++) {
        int x = v[i], j = i - 1;
        while (j >= 0 && v[j] > x) { v[j + 1] = v[j]; j--; }
        v[j + 1] = x;
    }
}

//! count i64 i8 > i32
int count(const char *s, char c) { int n = 0; for (; *s; s++) if (*s == c) n++; return n; }

//! add_one i32 > i32
int add_one(int a) { return a + 1; }

//! add_wide i64 i64 > i64
long add_wide(long a, long b) { return a + b; }

//! bump > -
void bump(void) { counter++; }

//! set_counter i32 > -
void set_counter(int v) { counter = v; }

//! max_byte i8 i8 > i8
unsigned char max_byte(unsigned char a, unsigned char b) { return a > b ? a : b; }

//! low_half i16 > i16
short low_half(short x) { return (short)(x * 3 + 1); }

//! seven i32 i32 i32 i32 i32 i32 i64 > i64
long seven(int a, int b, int c, int d, int e, int f, long g) { return (long)a * b + c * d + e - f + g; }

//! nine i64 i64 i64 i64 i64 i64 i32 i64 i32 > i64
long nine(long a, long b, long c, long d, long e, long f, int g, long h, int i) { return a ^ b ^ c ^ d ^ e ^ f ^ g ^ h ^ i; }

//! half f64 > f64
double half(double x) { return x / 2; }

//! blend f64 f64 i32 > f64
double blend(double a, double b, int n) { double r = a; while (n-- > 0) r = r * 0.5 + b; return r; }

//! scale f32 i32 > f32
float scale(float x, int n) { return x * (float)n; }

//! collect f64 > -
void collect(double x) { total += x; }

//! truncated f64 > i32
int truncated(double x) { return (int)x; }

//! length i64 > i32
int length(const struct node *n) { int k = 0; while (n) { k++; n = n->next; } return k; }

//! find i64 i32 > i64
struct node *find(struct node *n, int key) { while (n && n->key != key) n = n->next; return n; }

//! fresh i32 i64 > i64
struct node *fresh(int key, const char *name) {
    struct node *n = malloc(sizeof *n);
    if (!n) exit(1);
    n->next = 0;
    n->key = key;
    strncpy(n->name, name, sizeof n->name - 1);
    n->name[sizeof n->name - 1] = 0;
    return n;
}

//! factorial i32 > i64
__attribute__((noinline)) unsigned long factorial(unsigned n) { return n < 2 ? 1 : n * factorial(n - 1); }

//! fib i32 > i32
__attribute__((noinline)) int fib(int n) { return n < 2 ? n : fib(n - 1) + fib(n - 2); }

//! gcd i32 i32 > i32
unsigned gcd(unsigned a, unsigned b) { while (b) { unsigned t = a % b; a = b; b = t; } return a; }

//! divide i32 i32 > i32
int divide(int a, int b) { return b ? a / b : 0; }

//! both_parts i64 i64 i64 > i64
long both_parts(long a, long b, long *rest) { *rest = a % b; return a / b; }

//! print_all i64 i32 > -
void print_all(const int *v, int n) { for (int i = 0; i < n; i++) printf("%d: %d\n", i, v[i]); }

//! report i64 f64 i64 > i32
int report(const char *what, double x, long n) { return printf("%s %.3f %ld of %d\n", what, x, n, counter); }

//! reversed i64 > -
void reversed(char *s) {
    size_t n = strlen(s);
    for (size_t i = 0; i < n / 2; i++) { char t = s[i]; s[i] = s[n - 1 - i]; s[n - 1 - i] = t; }
}

//! digits i32 i64 > i32
int digits(unsigned v, char *out) {
    char buffer[16];
    int n = 0;
    do { buffer[n++] = (char)('0' + v % 10); v /= 10; } while (v);
    for (int i = 0; i < n; i++) out[i] = buffer[n - 1 - i];
    out[n] = 0;
    return n;
}

//! histogram i64 i64 > i32
int histogram(const unsigned char *p, long n) {
    int seen[8] = {0};
    int best = 0;
    for (long i = 0; i < n; i++) seen[p[i] & 7]++;
    for (int i = 1; i < 8; i++) if (seen[i] > seen[best]) best = i;
    return best;
}

//! grade i32 > i32
int grade(int points) {
    switch (points / 10) {
    case 10: case 9: return 'A';
    case 8: return 'B';
    case 7: return 'C';
    case 6: return 'D';
    default: return 'F';
    }
}

//! swap i64 i64 > -
void swap(int *a, int *b) { int t = *a; *a = *b; *b = t; }

//! apply i64 i32 > i32
int apply(int (*f)(int), int x) { return f(x) + 1; }

//! is_even i32 > i32
int is_even(int x) { return (x & 1) == 0; }

//! between i32 i32 i32 > i32
int between(int x, int low, int high) { return x >= low && x <= high; }

//! fill i64 i8 i64 > -
void fill(unsigned char *p, unsigned char v, unsigned long n) { while (n--) *p++ = v; }

//! remember i32 i64 > -
void remember(int i, long v) { if (i >= 0 && i < 16) table[i] = v; }

//! parse i64 > i32
int parse(const char *s) { int a = 0, b = 0; if (sscanf(s, "%d,%d", &a, &b) != 2) return -1; return a * 100 + b; }

int main(int argc, char **argv) {
    int v[5] = {3, 1, 2, argc, 5};
    char text[32] = "hello";
    long rest;
    sort(v, 5);
    print_all(v, sum(v, 5) > 3 ? 5 : 4);
    reversed(text);
    collect(half(argc) + blend(1, 2, argc) + scale(2, argc));
    struct node *n = fresh(argc, argv[0]);
    n->next = fresh(count(text, 'l'), "x");
    report(text, total, seven(1, 2, 3, 4, 5, argc, 7) + nine(1, 2, 3, 4, 5, 6, 7, argc, 9));
    set_counter(length(n) + add_one(argc) + (int)add_wide(1, argc) + max_byte(3, argc) + low_half(argc));
    bump();
    remember(argc, both_parts(17, argc + 1, &rest));
    swap(&v[0], &v[1]);
    fill((unsigned char *)text, 'x', 3);
    find(n, 3);
    return (int)factorial(5) + fib(argc) + gcd(12, argc) + divide(5, argc) + truncated(total) + digits(123, text)
        + histogram((unsigned char *)text, 5) + grade(argc) + apply(is_even, argc) + between(argc, 1, 3) + parse("1,2");
}
