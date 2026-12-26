// A switch on a sixteen-bit value: the index is masked in the whole register, and the bound is checked on its lower
// sixteen bits. The check is not used for the jump, so the table is read one entry too far.
#include <stdio.h>
unsigned short ring[32];
int sink;
__attribute__((noinline)) void turn(unsigned at) {
    unsigned short kind = (ring[at & 31] + 5) & 15;
    switch (kind) {
    case 0: sink += 3; break;
    case 1: sink ^= at; break;
    case 2: puts("two"); break;
    case 3: sink *= 5; break;
    case 4: sink -= at; break;
    case 5: puts("five"); break;
    case 6: sink += at * 7; break;
    default: sink = 1; break;
    }
}
int main(void) {
    for (int i = 0; i < 32; i++) ring[i] = i * 3;
    for (int i = 0; i < 24; i++) { turn(i); printf("%d\n", sink); }
    return 0;
}
