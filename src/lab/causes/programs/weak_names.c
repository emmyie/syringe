// Names that may be missing: the address of a weak name that nobody supplies is 0. A compiler drops a test for that if
// the C does not say that the name is weak, and then calls 0. The first two are missing here and the others are not.
#include <stdio.h>
extern void hook(int) __attribute__((weak));
extern int option __attribute__((weak));
extern char **environ __attribute__((weak));
extern int puts(const char *) __attribute__((weak));

__attribute__((weak, noinline)) void mine(int a) { printf("mine %d\n", a); }
__attribute__((noinline)) void other(int a) { printf("other %d\n", a); }
__attribute__((noinline)) void run(void (*p)(int), int a) { p(a); }

__attribute__((noinline)) int missing(int a) {
    if (hook) hook(a);
    if (&option) return option + a;
    return a;
}
__attribute__((noinline)) void choose(int a) {
    run(hook ? hook : other, a);
    if (mine) mine(a);
}
__attribute__((noinline)) int there(void) {
    if (puts) puts("there");
    return &environ != 0;
}

int main(void) {
    printf("%d\n", missing(3));
    choose(4);
    printf("%d\n", there());
    return 0;
}
