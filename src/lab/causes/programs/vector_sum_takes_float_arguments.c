// A vectorised sum of shorts widens them by interleaving with a register nobody has set and shifting its bits
// out again. The function takes nothing.
#include <stdio.h>
short cells[16];
__attribute__((noinline)) int total(void) { int s = 0; for (int i = 0; i < 16; i++) s += cells[i]; return s; }
int main(void) { for (int i = 0; i < 16; i++) cells[i] = i - 9; printf("%d\n", total()); return 0; }
