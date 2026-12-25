#include <stdio.h>
int slots[16];
int *locate(unsigned short a);
int main(void) { printf("%ld\n", (long)(locate(3) - slots)); return 0; }
