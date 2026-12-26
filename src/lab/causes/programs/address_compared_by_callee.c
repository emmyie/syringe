// Constants whose address means something: the callee does not read them, it compares where they lie, itself or through
// one more function. The caller only hands the address on, so nothing in it says that a copy is not good enough.
#include <stdio.h>
static const char unset[] = "unset";
static const int none[4] = {1, 2, 3, 4};
static int seen;

__attribute__((noinline)) int is_unset(const char *s) { return s == unset; }
__attribute__((noinline)) int through(const char *s) { seen++; return is_unset(s) + seen; }
__attribute__((noinline)) int is_none(const int *p) { return p == none; }

__attribute__((noinline)) int text(int a) { return is_unset(unset) + a; }
__attribute__((noinline)) int text_further_on(int a) { return through(unset) + a; }
__attribute__((noinline)) int numbers(int a) { return is_none(none) + a; }

int main(void) {
    puts(unset);
    printf("%d %d %d\n", text(5), text_further_on(1), numbers(4));
    return 0;
}
