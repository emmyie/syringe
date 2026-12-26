// The index of the switch is key & 5, so only 0, 1, 4 and 5 happen. Clang fills the entries 2 and 3 of the jump
// table with the address behind the last instruction of the function. The engine takes every number up to 5 for
// possible: with symbols it finds no code there and refuses; stripped, it goes on into the next function.
#include <stdio.h>
int cells[8];
long sum;

__attribute__((noinline)) void jot(long x) { sum += x; }

__attribute__((noinline)) void pick(unsigned key, int n) {
    switch (key & 5) {
    case 0: cells[0] += n; jot(n); break;
    case 1: cells[1] ^= n; break;
    case 4: jot(cells[2]); cells[3] = n; break;
    case 5: cells[4] -= n; jot(cells[4]); break;
    }
}

__attribute__((noinline)) int after_pick(int x) { return cells[x & 7] * 3; }

int main(void) {
    for (unsigned i = 0; i < 16; i++) pick(i, i + 1);
    printf("%d %d %d %d %d %ld %d\n", cells[0], cells[1], cells[2], cells[3], cells[4], sum, after_pick(4));
    return 0;
}
