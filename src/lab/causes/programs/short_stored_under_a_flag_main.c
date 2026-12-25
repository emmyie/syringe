#include <stdio.h>
extern unsigned short cell;
void last(int count, int value);
int main(void) { last(3, 77); printf("%d ", cell); last(0, 5); printf("%d\n", cell); return 0; }
