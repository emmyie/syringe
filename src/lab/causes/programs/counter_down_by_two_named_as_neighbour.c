// A walk that steps down by 2 from an even start while i > 0: the counter is never 1, but the test alone reads as
// i >= 1. A name chosen from that lower end belongs to the array in front.
#include <stdio.h>
unsigned char front[1] = {65};
unsigned char back[3] = {10, 20, 30};
unsigned int low[4] = {1, 2, 3, 4};
unsigned int high[8] = {100, 200, 300, 400, 500, 600, 700, 800};

__attribute__((noinline)) unsigned long bytes(void) {
    unsigned long sum = 0;
    long i = 2;
    while (i > 0) { i -= 2; sum = sum * 31 + back[i]; }
    return sum;
}

__attribute__((noinline)) unsigned long words(void) {
    unsigned long sum = 0;
    int i = 8;
    while (i > 0) { i -= 2; sum = sum * 31 + high[i]; }
    return sum;
}

int main(void) {
    printf("%lu %lu %d %u\n", bytes(), words(), front[0], low[0]);
    return 0;
}
