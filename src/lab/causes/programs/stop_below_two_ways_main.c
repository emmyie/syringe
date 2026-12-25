#include <stdio.h>
extern unsigned char table[64];
int count(int, int);
int main(void) { table[0] = 9; table[4] = 9; table[12] = 9; printf("%d %d\n", count(9, 1), count(9, 0)); return 0; }
