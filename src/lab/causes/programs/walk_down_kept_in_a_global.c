// A pointer that is a variable of the program walks down through an array, writes each element and reads it again.
// The write keeps the pointer from being carried over, so it is read back: what it is then is what was stored last,
// not where the walk started.
#include <stdio.h>
unsigned wheel[16];
int after[4];
unsigned *p;
__attribute__((noinline)) unsigned stir(void) {
    unsigned total = 0;
    for (p = wheel + 16; p != wheel;) {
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
