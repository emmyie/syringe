// Clang makes an array of texts that only a function returns from into a table of distances: 32 bits each, from the table to
// the text. So no instruction and no relocation names those texts. Another function names one of them by itself, and a
// third one compares the two addresses.
#include <stdio.h>
__attribute__((noinline)) const char *name_of(unsigned which) {
    switch (which) {
        case 0: return "north";
        case 1: return "east";
        case 2: return "south";
        case 3: return "west";
        default: return "nowhere";
    }
}
__attribute__((noinline)) int is_it(const char *a, const char *b) { return a == b; }
int (*volatile compare)(const char *, const char *) = is_it;
__attribute__((noinline)) int is_south(unsigned which) { return compare(name_of(which), "south") * 10 + 1; }
int main(void) {
    for (unsigned i = 0; i < 5; i++) printf("%s %d\n", name_of(i), is_south(i));
    return 0;
}
