#include <stdio.h>
long sink = 77;
long collect(long);
int main(void) { printf("%ld %ld\n", collect(1), collect(2)); return 0; }
