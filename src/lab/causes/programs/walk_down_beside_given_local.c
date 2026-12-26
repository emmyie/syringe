// The walk goes down: it starts at the address behind the array, which is where the next variable begins, and stops
// at the array. Because a local is given to a function, the pointer stays a frame variable, and the start keeps the
// name of the next variable: the C walks in front of that one. walk_pointer_beside_narrow_local is the walk upwards.
#include <stdio.h>
unsigned wheel[16];
int after[4];

__attribute__((noinline)) void hand_over(int *where) { *where = 5; }

__attribute__((noinline)) unsigned stir(unsigned key) {
    int spare;
    hand_over(&spare);
    unsigned total = spare;
    for (unsigned *p = wheel + 16; p != wheel;) {
        --p;
        unsigned before = *p;
        *p = before ^ key;
        total += before;
    }
    return total;
}

int main(void) {
    for (int i = 0; i < 16; i++) wheel[i] = i;
    after[0] = 9;
    unsigned a = stir(3);
    printf("%u %d %u %u\n", a, after[0], wheel[0], wheel[15]);
    return 0;
}
