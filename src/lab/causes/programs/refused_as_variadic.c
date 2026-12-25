// Four fixed parameters. A pointer kept only under a flag lives in the register whose low byte tells a variadic
// function how many vector registers are used.
#include <stdio.h>
long cells[8];
long *cursor;
__attribute__((noinline)) long visit(long a, long b, long c, int bar) {
    for (int i = 0; i < 12; i++)
        if (i > bar) cursor = &cells[i & 7];
    return a + b + c;
}
int main(void) {
    cursor = cells;
    visit(1, 2, 3, 5);
    printf("%d\n", (int)(cursor - cells));
    return 0;
}
