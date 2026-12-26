// Two tables of texts side by side, each read with an index of 0 or 1. Without symbols the C reads the second as
// elements 2 and 3 of the first: right only while they lie side by side, and there is no warning.
#include <stdio.h>
#include <string.h>
const char *first[2] = {"ab", "the quick fox"};
const char *second[2] = {"::", "xy z"};

__attribute__((noinline)) unsigned long f(unsigned p) {
    unsigned long sum = strlen(first[p % 2]) + (unsigned long)first[p % 2][0];
    return sum * 31 + strlen(second[p % 2]) + (unsigned long)second[p % 2][0];
}

int main(void) {
    printf("%lu %lu\n", f(0), f(1));
    return 0;
}
