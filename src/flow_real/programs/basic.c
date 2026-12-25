#include <stdio.h>
#include <stdlib.h>
#include <string.h>

volatile int sink;
int table[64];
struct pair { int a, b; char name[12]; };
struct pair pairs[8];

__attribute__((noinline)) int sum(const int *p, int n) {
    int s = 0;
    for (int i = 0; i < n; i++) s += p[i];
    return s;
}
__attribute__((noinline)) unsigned gcd(unsigned a, unsigned b) {
    while (b) { unsigned t = a % b; a = b; b = t; }
    return a;
}
__attribute__((noinline)) int fib(int n) { return n < 2 ? n : fib(n - 1) + fib(n - 2); }
__attribute__((noinline)) void die(const char *why) { fprintf(stderr, "%s\n", why); exit(1); }
__attribute__((noinline)) int checked(int x) {
    if (x < 0) die("negative");
    return x * 3;
}
__attribute__((noinline)) static int odd(unsigned n);
__attribute__((noinline)) static int even(unsigned n) { return n == 0 ? 1 : odd(n - 1); }
static int odd(unsigned n) { return n == 0 ? 0 : even(n - 1); }
__attribute__((noinline)) int apply(int (*f)(int), int x) { return f(x); }
__attribute__((noinline)) int twice(int x) { return 2 * x; }
__attribute__((noinline)) int thrice(int x) { return 3 * x; }
__attribute__((noinline)) int dispatch(unsigned op, int x) {
    static int (*const ops[3])(int) = { twice, thrice, checked };
    if (op < 3) return ops[op](x);
    return -1;
}
__attribute__((noinline)) int tail(int x) { return checked(x + 1); }
__attribute__((noinline)) long divide(long a, long b) { return b ? a / b + a % b : 0; }
__attribute__((noinline)) void fill(int n) { for (int i = 0; i < n && i < 64; i++) table[i] = i * i - 7; }
__attribute__((noinline)) int find(const char *name) {
    for (int i = 0; i < 8; i++) if (strcmp(pairs[i].name, name) == 0) return pairs[i].a;
    return -1;
}

int main(int argc, char **argv) {
    fill(argc * 10);
    for (int i = 0; i < 8; i++) { snprintf(pairs[i].name, sizeof pairs[i].name, "n%d", i); pairs[i].a = i; }
    int r = sum(table, 64) + gcd(1071, 462) + fib(12) + even(10) + apply(twice, argc) + dispatch(argc % 4, 5);
    r += tail(argc) + divide(argc * 100, 7) + find(argc > 1 ? argv[1] : "n3");
    if (r == 12345) abort();
    printf("%d\n", r);
    return 0;
}
