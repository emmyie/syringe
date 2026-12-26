// walk_down_beside_given_local, but the element is written through the pointer and read again, not read first. The walk
// starts at the address behind the array, where the next variable begins, and that address keeps the next one's name:
// the C walks in front of after. No warning.
#include <stdio.h>
unsigned wheel[16];
int after[4];

__attribute__((noinline)) void hand_over(int *where) { *where = 5; }

__attribute__((noinline)) unsigned stir(void) {
    int spare;
    hand_over(&spare);
    unsigned total = spare;
    for (unsigned *p = wheel + 16; p != wheel;) {
        --p;
        (*p)++;
        total += *p;
    }
    return total;
}

int main(void) {
    for (int i = 0; i < 16; i++) wheel[i] = i;
    after[0] = 9;
    unsigned a = stir();
    printf("%u %d %u %u\n", a, after[0], wheel[0], wheel[15]);
    return 0;
}
