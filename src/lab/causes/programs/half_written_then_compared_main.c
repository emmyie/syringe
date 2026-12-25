#include <stdio.h>
unsigned short pick(unsigned short a, int b);
unsigned short (*volatile via_ptr)(unsigned short, int) = pick;
int main(void) { printf("%d %d\n", via_ptr(8, 1), via_ptr(65535, 4)); return 0; }
