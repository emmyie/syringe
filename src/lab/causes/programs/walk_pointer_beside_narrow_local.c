// Built without optimisation, a loop keeps its pointer in the frame and stops at the address behind the array,
// which is where the next variable begins. Because another local is given to a function, the pointer stays a
// frame variable for the decompiler too. A four-byte local that ends right below it is then enough: the end keeps
// the name of the next variable, and the C is right only while the two stay where they were.
#include <stdio.h>
unsigned wheel[16];
int after[4];

__attribute__((noinline)) void hand_over(int *where) { *where = 5; }

__attribute__((noinline)) unsigned stir(unsigned key) {
    int spare;
    hand_over(&spare);
    unsigned total = spare;
    for (unsigned *p = wheel; p != wheel + 16; p++) {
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
