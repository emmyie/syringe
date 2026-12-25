// A pointer is kept in a register during the loop and stored afterwards only if a flag says it was set. On the
// other path the register was never written and is never used.
#include <stdio.h>
long cells[8];
long *cursor;
__attribute__((noinline)) long visit(int bar, long a, long b, long c, long d, long e) {
    for (int i = 0; i < 12; i++)
        if (i > bar) cursor = &cells[i & 7];
    return a + b + c + d + e;
}
int main(void) {
    cursor = cells;
    visit(5, 1, 2, 3, 4, 5);
    printf("%d\n", (int)(cursor - cells));
    return 0;
}
