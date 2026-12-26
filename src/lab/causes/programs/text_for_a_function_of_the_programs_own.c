// The text goes to a function of the program's own, so the decompiler cannot know that it is read only up to its
// first zero. Zeros lie between it and the next thing the function uses, and it cannot say how far the text goes.
// With printf itself in the same place there is no warning.
#include <stdarg.h>
#include <stdio.h>
__attribute__((noinline)) void print_line(const char *pattern, ...) {
    va_list others;
    va_start(others, pattern);
    vprintf(pattern, others);
    va_end(others);
}
extern const long steps[4];
__attribute__((noinline)) void report(unsigned n) { print_line("n=%ld\n", steps[n & 3]); }
const long steps[4] __attribute__((aligned(32))) = {3, 5, 7, 11};
int main(void) { report(5); return 0; }
