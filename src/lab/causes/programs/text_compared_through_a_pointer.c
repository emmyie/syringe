// A function hands a text to another one through a pointer to a function, and that one compares the address with the same
// one. In the C the text would be a copy of its own, and nothing says so, because nobody can see which function it is.
// The answer has a warning, but about something else (what the called function takes is a guess): nothing speaks of the
// address, so this counts as wrong without a warning.
// The name of the text stays in the assembler, so the program has none for it.
#include <stdio.h>
static const char unset[] __asm__(".Lunset") = "unset";
static int is_default(const char *name) { return name == unset; }
static int is_long(const char *name) { return name[0] == 'u' && name[1] == 'n' && name[2] == 0; }
int (*asked)(const char *) = is_default;
__attribute__((noinline)) int ask(int times) {
    int sum = times;
    for (int i = 0; i < times; i++) sum += asked(unset) + 1;
    return sum;
}
int main(int count, char **words) {
    if (count > 1) asked = is_long;
    printf("%d\n", ask(3));
    return 0;
}
