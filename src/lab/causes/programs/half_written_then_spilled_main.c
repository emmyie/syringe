#include <stdio.h>
short keep(int, long);
void touch(long *p) { *p += 1; }
int main(void) { printf("%d\n", keep(-3, 1)); return 0; }
