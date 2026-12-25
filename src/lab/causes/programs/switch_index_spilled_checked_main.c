#include <stdio.h>
long route(int value, long rounds);
int main(void) { for (int i = 0; i < 8; i++) printf("%ld ", route(i, 2)); puts(""); return 0; }
