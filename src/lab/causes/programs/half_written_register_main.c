#include <stdio.h>
unsigned mix(unsigned a, unsigned b, int n);
int main(void) { printf("%u %u\n", mix(3, 4, 2), mix(65533, 0, 3)); return 0; }
