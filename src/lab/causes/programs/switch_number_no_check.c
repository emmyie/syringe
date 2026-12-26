// A switch on a number that a call writes into the frame. The compiler knows from the source that it is at most four
// and reads the table with no check.
#include <stdio.h>
volatile int noise;
__attribute__((noinline)) void read_kind(int *out, int k) { *out = k % 5; noise++; }
__attribute__((noinline)) int route(int k) {
    int kind;
    read_kind(&kind, k);
    switch (kind) {
    case 0: noise += 3; return 10;
    case 1: noise ^= 5; return 11;
    case 2: noise -= 7; return 12;
    case 3: noise *= 9; return 13;
    case 4: noise |= 11; return 14;
    default: __builtin_unreachable();
    }
}
int main(void) {
    for (int i = 0; i < 12; i++) printf("%d ", route(i));
    puts("");
    puts("what stands behind the table is some other thing that the program refers to");
    return 0;
}
