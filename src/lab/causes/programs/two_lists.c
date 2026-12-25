/* Two lists, one behind the other, and both used in one function by an index with no known bound: a list of texts, and
   then texts again or functions. Hard, because the first one ends at its last text, which says nothing about the
   second. The names of the lists stay in the assembler, so the program has none for them. */
extern int printf(const char *, ...);
#define APART __attribute__((noinline))

int twice(int x) { return 2 * x; }
int square(int x) { return x * x; }
int negative(int x) { return -x; }

static const char *const colours[] __asm__(".Lcolours") = {"red", "green", "dark blue", "yellow"};
static const char *const sizes[] __asm__(".Lsizes") = {"small", "wide", "very tall", "huge"};
static int (*const steps[])(int) __asm__(".Lsteps") = {twice, square, negative, twice};

APART int two_letters(unsigned n, unsigned m) { return colours[n][0] * 256 + sizes[m][0]; }
APART const char *either(unsigned n, int which) { return which ? colours[n] : sizes[n]; }
APART int letter_and_step(unsigned n, unsigned m) { return sizes[n][0] + (steps[m] == square); }
APART int step_of_letter(unsigned n, unsigned m) { return steps[m](sizes[n][1]); }

int main(void) {
    for (unsigned n = 0; n < 4; n++) {
        printf("%d %s %s\n", two_letters(n, 3 - n), either(n, 0), either(n, 1));
        printf("%d %d\n", letter_and_step(n, 3 - n), step_of_letter(n, n));
    }
    return 0;
}
