// Without optimisation the address a switch jumps to passes through rax. The jump becomes a switch in the C, but
// the load from the table stays behind, and the table is declared as data. Its contents are addresses inside this
// function, which no C can hold, so the answer does not link.
#include <stdio.h>
unsigned total, extra;
__attribute__((noinline)) void add_up(int kind, int turns) {
    switch (kind) {
    case 0: total += 5; break;
    case 1: total ^= extra; break;
    case 2: extra = total * 3; break;
    case 3:
        for (int left = turns; left; left--)
            total += left;
        break;
    case 4: total -= extra; break;
    case 5: extra++; break;
    }
}
int main(void) {
    for (int k = 0; k < 7; k++) add_up(k, 4);
    add_up(3, 0);
    printf("%u %u\n", total, extra);
    return 0;
}
