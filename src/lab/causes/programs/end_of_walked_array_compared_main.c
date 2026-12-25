#include <stdio.h>
int total(void);
void sink(long *p) { p[0] = 0; }
int main(void) { printf("%d\n", total()); return 0; }
